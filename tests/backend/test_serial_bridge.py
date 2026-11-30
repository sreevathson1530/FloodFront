"""tools/serial_bridge.py: line handling, buffering and messages for the hardware team."""

import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("serial_bridge", Path(__file__).resolve().parents[2] / "tools" / "serial_bridge.py")
bridge_mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge_mod)


def test_json_line_is_stamped_with_bridge_time():
    pkt = bridge_mod.prepare_packet('{"schema":"floodfront.sensor.v1","node_id":"FF-N01"}\r\n', "2026-11-29T15:30:00.000Z")
    assert pkt == {"schema": "floodfront.sensor.v1", "node_id": "FF-N01", "bridge_received_at": "2026-11-29T15:30:00.000Z"}


def test_existing_bridge_time_is_kept():
    pkt = bridge_mod.prepare_packet('{"bridge_received_at":"x"}', "y")
    assert pkt["bridge_received_at"] == "x"


def test_log_lines_and_broken_json_are_not_packets():
    assert bridge_mod.prepare_packet("LoRa init OK at 866.0 MHz", "t") is None
    assert bridge_mod.prepare_packet("{not json", "t") is None
    assert bridge_mod.prepare_packet("", "t") is None


class FakeBackend:
    def __init__(self, replies):
        self.replies = list(replies)
        self.sent = []

    def post(self, path, body):
        self.sent.append((path, body))
        return self.replies.pop(0)


def test_packets_wait_while_backend_is_down_then_flush_in_order():
    backend = FakeBackend([(0, {"message": "refused"}), (201, {"depth_cm": 1}), (201, {"depth_cm": 2})])
    b = bridge_mod.Bridge(backend, "FF-GW01")
    b.enqueue({"seq": 1})
    b.enqueue({"seq": 2})
    b.flush()
    assert len(b.pending) == 2 and b.backend_up is False
    b.flush()
    assert len(b.pending) == 0 and [body["seq"] for _, body in backend.sent] == [1, 1, 2]


def test_rejected_packets_are_not_retried():
    backend = FakeBackend([(422, {"error": "unknown_node", "message": "Node FF-N09 is not registered."})])
    b = bridge_mod.Bridge(backend, "FF-GW01")
    b.enqueue({"seq": 1, "node_id": "FF-N09"})
    b.flush()
    assert len(b.pending) == 0


def test_buffer_keeps_the_newest_1000():
    b = bridge_mod.Bridge(FakeBackend([]), "FF-GW01")
    for i in range(1005):
        b.enqueue({"seq": i})
    assert len(b.pending) == 1000 and b.pending[0]["seq"] == 5 and b.dropped == 5


def test_rejection_message_names_the_field():
    text = bridge_mod.describe(422, {"error": "invalid_packet", "message": "bad",
                                     "problems": [{"field": "readings.temp_c", "problem": "too big", "got": 85}]},
                               {"node_id": "FF-N01", "boot_count": 1, "seq": 2})
    assert "REJECTED FF-N01 boot 1 seq 2" in text and "readings.temp_c: too big (got 85)" in text
