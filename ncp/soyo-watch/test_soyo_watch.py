"""soyo-watch 상태 전이 시험. 실행: python3 -m unittest ncp/soyo-watch/test_soyo_watch.py"""

import importlib.machinery
import importlib.util
import os
import shutil
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
_loader = importlib.machinery.SourceFileLoader("soyo_watch", os.path.join(HERE, "soyo-watch"))
_spec = importlib.util.spec_from_loader("soyo_watch", _loader)
sw = importlib.util.module_from_spec(_spec)
_loader.exec_module(sw)

KST = sw.KST


def at(s):
    return datetime.fromisoformat(s).replace(tzinfo=KST)


class Harness:
    """main()과 같은 순서(load → step → save → flush)를 시각과 점검 결과를 주입해 돌린다."""

    def __init__(self, tmp, threshold=3):
        self.state_file = os.path.join(tmp, "state.json")
        self.webhook = os.path.join(tmp, "webhook")
        with open(self.webhook, "w") as f:
            f.write("https://discord.invalid/api/webhooks/x/y\n")
        self.args = sw.parse_args([
            "--target", "172.16.1.250", "--threshold", str(threshold),
            "--state-file", self.state_file, "--webhook-file", self.webhook,
        ])
        self.sent = []
        self.fail_send = False

    def _send(self, url, text, timeout=10):
        if self.fail_send:
            raise OSError("network down")
        self.sent.append(text)

    def run(self, when, up):
        now = at(when)
        state = sw.load_state(self.state_file, self.args.target)
        sw.step(state, [6443, 22] if up else [], now, self.args, lambda: now - timedelta(minutes=4))
        sw.save_state(self.state_file, state)
        with mock.patch.object(sw, "send_discord", self._send):
            sw.flush(state, self.args)
        return state


class StateMachineTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.h = Harness(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_down_alert_once_then_recovery(self):
        h = self.h
        h.run("2026-12-21T20:24:00", True)
        h.run("2026-12-21T20:25:00", False)
        h.run("2026-12-21T20:26:00", False)
        self.assertEqual(h.sent, [], "기준(3회) 전에는 알리지 않는다")
        h.run("2026-12-21T20:27:00", False)
        self.assertEqual(len(h.sent), 1)
        self.assertIn("soyo 전원 / 집 네트워크 확인 필요", h.sent[0])
        self.assertIn("2026-12-21 20:27:00 KST", h.sent[0])
        self.assertIn("4분 전", h.sent[0])
        self.assertIn("장 시간(평일 08:30~15:30) 밖", h.sent[0])  # 월요일 저녁
        for minute in range(28, 60):
            h.run(f"2026-12-21T20:{minute:02d}:00", False)
        self.assertEqual(len(h.sent), 1, "다운이 이어져도 다시 알리지 않는다")
        h.run("2026-12-22T00:14:00", True)
        self.assertEqual(len(h.sent), 2)
        self.assertIn("soyo 복구", h.sent[1])
        self.assertIn("약 3시간 49분", h.sent[1])  # 첫 실패 20:25부터
        self.assertNotIn("장중", h.sent[1])
        h.run("2026-12-22T00:15:00", True)
        self.assertEqual(len(h.sent), 2)

    def test_short_blip_is_not_alerted(self):
        h = self.h
        h.run("2026-12-22T10:00:00", False)
        h.run("2026-12-22T10:01:00", False)
        h.run("2026-12-22T10:02:00", True)
        h.run("2026-12-22T10:03:00", False)
        h.run("2026-12-22T10:04:00", False)
        self.assertEqual(h.sent, [])

    def test_market_hours_emphasis_and_overlap(self):
        h = self.h
        for minute in (0, 1, 2):
            h.run(f"2026-12-22T09:0{minute}:00", False)  # 화요일 장중
        self.assertIn("자동매매 중단 상태", h.sent[0])
        h.run("2026-12-22T16:00:00", True)
        self.assertIn("장중 **6시간 30분**", h.sent[1])  # 09:00~15:30

    def test_state_survives_restart(self):
        h = self.h
        for minute in (0, 1, 2):
            h.run(f"2026-12-22T01:0{minute}:00", False)
        self.assertEqual(len(h.sent), 1)
        # 다른 프로세스(재부팅 후)처럼 새 하니스로 같은 상태 파일을 읽는다
        h2 = Harness(self._tmp.name)
        h2.run("2026-12-22T01:10:00", False)
        self.assertEqual(h2.sent, [], "재시작해도 같은 다운을 다시 알리지 않는다")
        h2.run("2026-12-22T01:11:00", True)
        self.assertEqual(len(h2.sent), 1)
        self.assertIn("soyo 복구", h2.sent[0])

    def test_send_failure_is_retried_in_order(self):
        h = self.h
        h.fail_send = True
        for minute in (0, 1, 2):
            h.run(f"2026-12-22T02:0{minute}:00", False)
        h.run("2026-12-22T02:05:00", True)
        self.assertEqual(h.sent, [])
        state = sw.load_state(h.state_file, h.args.target)
        self.assertEqual([p["kind"] for p in state["pending"]], ["down", "recovery"])
        h.fail_send = False
        h.run("2026-12-22T02:06:00", True)
        self.assertEqual(len(h.sent), 2)
        self.assertIn("soyo 응답 없음", h.sent[0])
        self.assertIn("soyo 복구", h.sent[1])
        self.assertEqual(sw.load_state(h.state_file, h.args.target)["pending"], [])

    def test_missing_webhook_behaves_like_dry_run(self):
        h = self.h
        os.unlink(h.webhook)
        with mock.patch("builtins.print") as printed:
            for minute in (0, 1, 2):
                h.run(f"2026-12-22T03:0{minute}:00", False)
        self.assertEqual(h.sent, [])
        self.assertTrue(any("soyo 응답 없음" in str(c) for c in printed.call_args_list))
        self.assertEqual(sw.load_state(h.state_file, h.args.target)["pending"], [])

    def test_dry_run_does_not_touch_default_state(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("SOYO_WATCH_STATE_FILE", None)
            args = sw.parse_args(["--dry-run"])
            self.assertNotEqual(args.state_file, sw.DEFAULTS["SOYO_WATCH_STATE_FILE"])
            args = sw.parse_args(["--dry-run", "--state-file", "/tmp/x.json"])
            self.assertEqual(args.state_file, "/tmp/x.json")


class TimeHelpersTest(unittest.TestCase):
    def test_market_hours(self):
        self.assertTrue(sw.in_market_hours(at("2026-12-22T08:30:00")))
        self.assertTrue(sw.in_market_hours(at("2026-12-22T15:29:59")))
        self.assertFalse(sw.in_market_hours(at("2026-12-22T15:30:00")))
        self.assertFalse(sw.in_market_hours(at("2026-12-26T10:00:00")))  # 토요일

    def test_overlap_spans_weekend(self):
        # 금 15:00 ~ 월 09:00 → 금 30분 + 월 30분
        secs = sw.market_overlap_seconds(at("2026-12-25T15:00:00"), at("2026-12-28T09:00:00"))
        self.assertEqual(secs, 3600)

    def test_duration(self):
        self.assertEqual(sw.fmt_duration(42), "42초")
        self.assertEqual(sw.fmt_duration(3 * 3600 + 49 * 60), "3시간 49분")
        self.assertEqual(sw.fmt_duration(86400 + 60), "1일 1분")


class CertTest(unittest.TestCase):
    """인증서 만료 알림: 기준일마다 한 번, 갱신되면 한 번, 1시간 간격."""

    NAME = "kube-apiserver 172.16.1.250:6443"

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.h = Harness(self._tmp.name)
        self.not_after = at("2027-12-28T21:18:27")

    def tearDown(self):
        self._tmp.cleanup()

    def run_cert(self, when, not_after=None, up=True):
        """main()처럼 step → (때가 되면) 인증서 점검 → save → flush. 읽은 횟수를 센다."""
        h, now = self.h, at(when)
        na = self.not_after if not_after is None else not_after
        state = sw.load_state(h.state_file, h.args.target)
        ok = [6443, 22] if up else []
        sw.step(state, ok, now, h.args, lambda: None)
        if sw.cert_check_due(state, now, h.args.cert_interval):
            self.reads = getattr(self, "reads", 0) + 1
            with mock.patch.object(sw, "peer_cert_not_after", return_value=na), \
                    mock.patch.object(sw.os.path, "exists", return_value=False):
                sw.cert_step(state, sw.read_certs(h.args, ok), now, h.args.cert_days)
            state["cert_checked_at"] = now.isoformat()
        sw.save_state(h.state_file, state)
        with mock.patch.object(sw, "send_discord", h._send):
            sw.flush(state, h.args)
        return state

    def test_each_threshold_once(self):
        h = self.h
        self.run_cert("2027-11-01T00:00:00")          # 57일 남음
        self.assertEqual(h.sent, [])
        self.run_cert("2027-11-29T00:00:00")          # 29일 → 30일 기준
        self.assertEqual(len(h.sent), 1)
        self.assertIn("인증서 만료 임박", h.sent[0])
        self.assertIn("2027-12-28 21:18:27 KST", h.sent[0])
        self.assertIn("kubeadm certs renew all", h.sent[0])
        self.run_cert("2027-11-30T00:00:00")
        self.assertEqual(len(h.sent), 1, "같은 기준은 다시 알리지 않는다")
        self.run_cert("2027-12-24T00:00:00")          # 4.9일 → 7일 기준 한 건(14일은 건너뜀)
        self.assertEqual(len(h.sent), 2)
        self.run_cert("2027-12-29T00:00:00")          # 만료
        self.assertEqual(len(h.sent), 3)
        self.assertIn("인증서 만료됨", h.sent[2])

    def test_first_check_late_sends_one(self):
        self.run_cert("2027-12-27T00:00:00")          # 처음 본 게 1.9일 전
        self.assertEqual(len(self.h.sent), 1)
        state = sw.load_state(self.h.state_file, self.h.args.target)
        self.assertEqual(state["certs"][self.NAME]["alerted"], [30, 14, 7, 3])

    def test_renewal_after_alert_is_announced(self):
        h = self.h
        self.run_cert("2027-12-20T00:00:00")
        self.assertEqual(len(h.sent), 1)
        renewed = at("2028-12-20T00:00:00")
        self.run_cert("2027-12-20T02:00:00", not_after=renewed)
        self.assertEqual(len(h.sent), 2)
        self.assertIn("인증서 갱신 확인", h.sent[1])
        self.run_cert("2027-12-20T04:00:00", not_after=renewed)
        self.assertEqual(len(h.sent), 2)

    def test_quiet_rotation_without_prior_alert(self):
        self.run_cert("2027-06-01T00:00:00")
        self.run_cert("2027-06-01T02:00:00", not_after=at("2028-06-01T00:00:00"))
        self.assertEqual(self.h.sent, [])

    def test_checked_hourly_not_every_minute(self):
        for minute in range(0, 60, 5):
            self.run_cert(f"2027-06-01T10:{minute:02d}:00")
        self.assertEqual(self.reads, 1)
        self.run_cert("2027-06-01T11:00:00")
        self.assertEqual(self.reads, 2)

    def test_apiserver_skipped_when_port_down(self):
        with mock.patch.object(sw, "peer_cert_not_after") as peer:
            certs = sw.read_certs(self.h.args, [22])
        peer.assert_not_called()
        self.assertEqual(certs[self.NAME], ("apiserver", None))

    def test_parse_enddate(self):
        self.assertEqual(sw.parse_enddate("notAfter=Jan  3 05:38:45 2027 GMT\n").isoformat(),
                         "2027-01-03T05:38:45+00:00")

    @unittest.skipUnless(shutil.which("openssl"), "openssl 없음")
    def test_file_cert_with_key_in_same_file(self):
        # kubelet-client-current.pem처럼 인증서와 키가 한 파일에 있어도 만료만 읽는다
        d = self._tmp.name
        key, crt = os.path.join(d, "k.pem"), os.path.join(d, "c.pem")
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "3",
                        "-subj", "/CN=t", "-keyout", key, "-out", crt], check=True, capture_output=True)
        both = os.path.join(d, "both.pem")
        with open(both, "w") as f:
            f.write(open(crt).read() + open(key).read())
        left = (sw.file_cert_not_after(both) - datetime.now(sw.timezone.utc)).total_seconds() / 86400
        self.assertAlmostEqual(left, 3, delta=0.01)


if __name__ == "__main__":
    unittest.main()
