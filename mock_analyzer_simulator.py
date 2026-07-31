#!/usr/bin/env python3
"""
Mock Analyzer Simulator
========================
Simulates a lab analyzer sending results over TCP.
Supports both ASTM E1394 and HL7 v2.x MLLP protocols.

Use this to test the full pipeline (listener → normalizer → DB → API → UI)
WITHOUT having physical hardware connected.

Usage:
    # ASTM mode (default) — acts as TCP server on localhost:5800
    python mock_analyzer_simulator.py --protocol astm

    # HL7 mode — acts as TCP server on localhost:5800
    python mock_analyzer_simulator.py --protocol hl7

    # Custom host/port, repeat 5 times, then exit
    python mock_analyzer_simulator.py --protocol astm --host 0.0.0.0 --port 5800 --repeat 5

    # Continuous mode (keep sending every 10 seconds)
    python mock_analyzer_simulator.py --protocol astm --repeat 0 --interval 10

The simulator acts as a TCP SERVER (listening for the middleware to connect in).
This matches the CelQuant Edge's architecture where the analyzer holds a static IP
and the LIS/middleware connects to it as a client.

To test the opposite direction (middleware as server), pass --mode server.
"""

import argparse
import asyncio
import datetime
import logging
import random
import struct
import sys

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    stream=sys.stdout,
)
logger = logging.getLogger(__name__)

# ============================================================
# ASTM E1394 Frame Builder
# ============================================================

ENQ = b"\x05"
ACK = b"\x06"
NAK = b"\x15"
STX = b"\x02"
ETX = b"\x03"
EOT = b"\x04"
CR  = b"\x0D"


def astm_checksum(data: bytes) -> bytes:
    """Compute ASTM LRC checksum. Returns 2 ASCII hex bytes."""
    total = sum(data) % 256
    return f"{total:02X}".encode("ascii")


def astm_frame(frame_num: int, record: str) -> bytes:
    """
    Wrap a single ASTM record in STX-framed format.
    Format: STX <frame_num> <record> CR ETX <checksum> CR
    """
    fn = str(frame_num % 8).encode("ascii")
    data = record.encode("ascii") + CR
    checksum_region = fn + data + ETX
    cs = astm_checksum(checksum_region)
    return STX + checksum_region + cs + CR


def build_astm_cbc_message(
    sample_id: str,
    patient_id: str = None,
    sample_type: str = "Whole blood",
) -> list[bytes]:
    """
    Build a complete ASTM E1394 CBC (Complete Blood Count) message.
    Returns list of byte strings to send in sequence.

    Record sequence:
      ENQ → (wait ACK) → H record → P record → O record → R records × N → L record → (wait ACK) → EOT
    """
    now = datetime.datetime.utcnow().strftime("%Y%m%d%H%M%S")
    patient_id = patient_id or f"PT{random.randint(10000, 99999)}"

    # Generate realistic CBC values with occasional flags
    def cbc_result(low, high, flag_if_out=True):
        val = round(random.uniform(low * 0.7, high * 1.3), 2)
        flag = ""
        if flag_if_out:
            if val > high:
                flag = "HH" if val > high * 1.2 else "H"
            elif val < low:
                flag = "LL" if val < low * 0.8 else "L"
        return val, flag

    results = {
        "WBC":  (cbc_result(4.0, 10.0),   "10^3/uL",  "4.00", "10.00"),
        "RBC":  (cbc_result(4.2, 5.4),    "10^6/uL",  "4.20", "5.40"),
        "HGB":  (cbc_result(12.0, 16.0),  "g/dL",     "12.00", "16.00"),
        "HCT":  (cbc_result(36.0, 48.0),  "%",        "36.00", "48.00"),
        "MCV":  (cbc_result(80.0, 100.0), "fL",       "80.00", "100.00"),
        "MCH":  (cbc_result(27.0, 33.0),  "pg",       "27.00", "33.00"),
        "MCHC": (cbc_result(32.0, 36.0),  "g/dL",     "32.00", "36.00"),
        "PLT":  (cbc_result(150.0, 400.0),"10^3/uL",  "150.00", "400.00"),
        "LYM":  (cbc_result(1.0, 3.0),    "10^3/uL",  "1.00", "3.00"),
        "MON":  (cbc_result(0.2, 0.8),    "10^3/uL",  "0.20", "0.80"),
        "NEU":  (cbc_result(2.0, 7.0),    "10^3/uL",  "2.00", "7.00"),
        "EOS":  (cbc_result(0.0, 0.4),    "10^3/uL",  "0.00", "0.40"),
        "BAS":  (cbc_result(0.0, 0.1),    "10^3/uL",  "0.00", "0.10"),
        "RDW":  (cbc_result(11.5, 14.5),  "%",        "11.50", "14.50"),
        "PLT":  (cbc_result(150.0, 400.0),"10^3/uL",  "150.00", "400.00"),
        "MPV":  (cbc_result(7.5, 12.5),   "fL",       "7.50", "12.50"),
    }

    # Build records
    h_record = f"H|\\^&|||CelQuant Edge^Meril|||||||P|LIS02-A2|{now}"
    p_record = f"P|1|{patient_id}||||||||"
    o_record = f"O|1|{sample_id}||^^^CBC|R|{now}|||||||A|{sample_type}||||||F"

    r_records = []
    for idx, (test_code, ((val, flag), unit, ref_low, ref_high)) in enumerate(results.items(), start=1):
        r_record = f"R|{idx}|^^^{test_code}|{val:.2f}|{unit}|{ref_low}-{ref_high}|{flag}||F"
        r_records.append(r_record)

    l_record = "L|1|N"

    # Build framed message
    frames = []
    frame_num = 1

    for record in [h_record, p_record, o_record] + r_records + [l_record]:
        frames.append(astm_frame(frame_num, record))
        frame_num = (frame_num % 8) + 1

    return frames


async def send_astm_message(
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
    sample_id: str,
    patient_id: str = None,
    delay_between_frames: float = 0.1,
) -> None:
    """Send a complete ASTM message with proper ENQ/ACK handshake."""
    peer = writer.get_extra_info("peername")
    logger.info(f"Sending ASTM CBC message | sample_id={sample_id} | peer={peer}")

    # Step 1: Send ENQ
    writer.write(ENQ)
    await writer.drain()
    logger.debug("  → Sent ENQ")

    # Step 2: Wait for ACK
    try:
        ack = await asyncio.wait_for(reader.read(1), timeout=5.0)
        if ack != ACK:
            logger.warning(f"  ✗ Expected ACK, got: {ack.hex()}")
            return
        logger.debug("  ← Received ACK")
    except asyncio.TimeoutError:
        logger.warning("  ✗ Timeout waiting for ACK after ENQ")
        return

    # Step 3: Send data frames (one per record)
    frames = build_astm_cbc_message(sample_id, patient_id)
    for i, frame in enumerate(frames):
        writer.write(frame)
        await writer.drain()
        logger.debug(f"  → Sent frame {i + 1}/{len(frames)}: {frame[:40]}...")
        await asyncio.sleep(delay_between_frames)

        # Wait for ACK after each frame
        try:
            ack = await asyncio.wait_for(reader.read(1), timeout=5.0)
            if ack != ACK:
                logger.warning(f"  ✗ Frame {i + 1}: Expected ACK, got: {ack.hex()}")
        except asyncio.TimeoutError:
            logger.warning(f"  ✗ Frame {i + 1}: Timeout waiting for ACK")

    # Step 4: Send EOT
    writer.write(EOT)
    await writer.drain()
    logger.info(f"  ✓ ASTM message sent | sample_id={sample_id} | {len(frames)} frames")


# ============================================================
# HL7 v2.x MLLP Message Builder
# ============================================================

MLLP_START = b"\x0B"       # VT
MLLP_END   = b"\x1C\x0D"  # FS + CR


def build_hl7_oru_message(
    sample_id: str,
    patient_id: str = None,
    msg_id: str = None,
) -> bytes:
    """
    Build a minimal HL7 v2.5 ORU^R01 message for a CBC panel.
    Returns raw bytes wrapped in MLLP framing.
    """
    now_hl7 = datetime.datetime.utcnow().strftime("%Y%m%d%H%M%S")
    patient_id = patient_id or f"PT{random.randint(10000, 99999)}"
    msg_id = msg_id or f"MSG{random.randint(100000, 999999)}"

    # Realistic CBC values
    wbc = round(random.uniform(3.5, 12.0), 2)
    rbc = round(random.uniform(3.8, 5.8), 2)
    hgb = round(random.uniform(10.5, 17.5), 2)
    hct = round(random.uniform(32.0, 52.0), 1)
    plt = round(random.uniform(100.0, 450.0), 0)

    wbc_flag = "H" if wbc > 10.0 else ("L" if wbc < 4.0 else "N")
    hgb_flag = "L" if hgb < 12.0 else ("H" if hgb > 16.0 else "N")

    msh = f"MSH|^~\\&|CelQuantEdge|MERIL|LIS|LAB|{now_hl7}||ORU^R01^ORU_R01|{msg_id}|P|2.5"
    pid = f"PID|1||{patient_id}^^^LAB||DOE^JOHN^^^||19800101|M"
    obr = f"OBR|1|{sample_id}|{sample_id}|58410-2^CBC panel^LN|||{now_hl7}|||||||{now_hl7}|||F"

    obx_rows = [
        f"OBX|1|NM|6690-2^WBC^LN||{wbc}|10*3/uL|4.00-10.00|{wbc_flag if wbc_flag != 'N' else ''}|||F",
        f"OBX|2|NM|789-8^RBC^LN||{rbc}|10*6/uL|4.20-5.40||||F",
        f"OBX|3|NM|718-7^HGB^LN||{hgb}|g/dL|12.00-16.00|{hgb_flag if hgb_flag != 'N' else ''}|||F",
        f"OBX|4|NM|4544-3^HCT^LN||{hct}|%|36.00-48.00||||F",
        f"OBX|5|NM|777-3^PLT^LN||{plt}|10*3/uL|150.00-400.00||||F",
    ]

    segments = [msh, pid, obr] + obx_rows
    hl7_message = "\r".join(segments) + "\r"
    hl7_bytes = hl7_message.encode("ascii")

    return MLLP_START + hl7_bytes + MLLP_END


async def send_hl7_message(
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
    sample_id: str,
    patient_id: str = None,
) -> None:
    """Send an HL7 MLLP message and wait for an ACK."""
    peer = writer.get_extra_info("peername")
    logger.info(f"Sending HL7 ORU^R01 message | sample_id={sample_id} | peer={peer}")

    mllp_frame = build_hl7_oru_message(sample_id, patient_id)
    writer.write(mllp_frame)
    await writer.drain()
    logger.debug(f"  → Sent MLLP frame ({len(mllp_frame)} bytes)")

    # Wait for HL7 ACK (wrapped in MLLP)
    try:
        ack_raw = await asyncio.wait_for(reader.read(4096), timeout=5.0)
        if ack_raw:
            logger.debug(f"  ← Received ACK ({len(ack_raw)} bytes): {ack_raw[:60]!r}")
            logger.info(f"  ✓ HL7 message sent | sample_id={sample_id}")
        else:
            logger.warning("  ✗ No ACK received")
    except asyncio.TimeoutError:
        logger.warning("  ✗ Timeout waiting for HL7 ACK")


# ============================================================
# Server / Client connection handlers
# ============================================================

async def handle_client_connection(
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
    protocol: str,
    repeat: int,
    interval: float,
) -> None:
    """Handle an incoming connection from the LIS middleware."""
    peer = writer.get_extra_info("peername")
    logger.info(f"LIS connected: {peer} | protocol={protocol.upper()}")

    count = 0
    try:
        while True:
            count += 1
            sample_id = f"SMP{random.randint(100000, 999999)}"
            patient_id = f"PT{random.randint(10000, 99999)}"

            if protocol == "astm":
                await send_astm_message(reader, writer, sample_id, patient_id)
            elif protocol == "hl7":
                await send_hl7_message(reader, writer, sample_id, patient_id)

            if repeat > 0 and count >= repeat:
                logger.info(f"Sent {count} message(s). Closing connection.")
                break

            logger.info(f"Next message in {interval}s... (Ctrl+C to stop)")
            await asyncio.sleep(interval)

    except (ConnectionResetError, BrokenPipeError):
        logger.warning(f"Connection closed by LIS: {peer}")
    except asyncio.CancelledError:
        pass
    finally:
        writer.close()
        logger.info(f"Connection to {peer} closed")


async def run_as_server(host: str, port: int, protocol: str, repeat: int, interval: float) -> None:
    """Run simulator as TCP server (default — waits for middleware to connect in)."""

    async def handler(reader, writer):
        await handle_client_connection(reader, writer, protocol, repeat, interval)

    server = await asyncio.start_server(handler, host=host, port=port)
    addr = server.sockets[0].getsockname()
    logger.info(f"Mock Analyzer Simulator listening on {addr[0]}:{addr[1]} [{protocol.upper()} mode]")
    logger.info("Configure your middleware to connect to this address as a CLIENT")
    logger.info("Press Ctrl+C to stop")

    async with server:
        await server.serve_forever()


async def run_as_client(host: str, port: int, protocol: str, repeat: int, interval: float) -> None:
    """Run simulator as TCP client (connects TO the middleware listening port)."""
    logger.info(f"Connecting to middleware at {host}:{port} [{protocol.upper()} mode]")

    count = 0
    while True:
        try:
            reader, writer = await asyncio.open_connection(host, port)
            count += 1
            sample_id = f"SMP{random.randint(100000, 999999)}"

            if protocol == "astm":
                await send_astm_message(reader, writer, sample_id)
            elif protocol == "hl7":
                await send_hl7_message(reader, writer, sample_id)

            writer.close()

            if repeat > 0 and count >= repeat:
                logger.info(f"Sent {count} message(s). Done.")
                break

            logger.info(f"Next message in {interval}s...")
            await asyncio.sleep(interval)

        except ConnectionRefusedError:
            logger.warning(f"Could not connect to {host}:{port} — retrying in 5s...")
            await asyncio.sleep(5)


# ============================================================
# Entry Point
# ============================================================

def main():
    parser = argparse.ArgumentParser(
        description="Mock Lab Analyzer Simulator — ASTM E1394 + HL7 v2.x MLLP",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "--protocol", choices=["astm", "hl7"], default="astm",
        help="Protocol to simulate: 'astm' (ASTM E1394) or 'hl7' (HL7 MLLP). Default: astm",
    )
    parser.add_argument(
        "--host", default="127.0.0.1",
        help="Host to bind/connect. Default: 127.0.0.1",
    )
    parser.add_argument(
        "--port", type=int, default=5800,
        help="TCP port. Default: 5800 (matches CelQuant Edge default)",
    )
    parser.add_argument(
        "--mode", choices=["server", "client"], default="server",
        help=(
            "'server' = simulator listens, middleware connects (default). "
            "'client' = simulator connects to middleware listener."
        ),
    )
    parser.add_argument(
        "--repeat", type=int, default=0,
        help="Number of messages to send (0 = continuous). Default: 0",
    )
    parser.add_argument(
        "--interval", type=float, default=10.0,
        help="Seconds between messages in continuous mode. Default: 10.0",
    )
    args = parser.parse_args()

    logger.info("=" * 60)
    logger.info("  Mock Lab Analyzer Simulator")
    logger.info(f"  Protocol : {args.protocol.upper()}")
    logger.info(f"  Mode     : {args.mode}")
    logger.info(f"  Host     : {args.host}:{args.port}")
    logger.info(f"  Repeat   : {'continuous' if args.repeat == 0 else args.repeat}")
    logger.info(f"  Interval : {args.interval}s")
    logger.info("=" * 60)

    try:
        if args.mode == "server":
            asyncio.run(run_as_server(args.host, args.port, args.protocol, args.repeat, args.interval))
        else:
            asyncio.run(run_as_client(args.host, args.port, args.protocol, args.repeat, args.interval))
    except KeyboardInterrupt:
        logger.info("Simulator stopped")


if __name__ == "__main__":
    main()
