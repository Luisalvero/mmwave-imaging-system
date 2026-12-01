"""Finite DCA1000 UDP receiver using TI SPRUIJ4A command/data formats.

Writes only received ADC payload; missing data are reported, never fabricated.
Studio controls the IWR6843 chirps separately through start-frames.lua.
"""
import argparse
import json
from pathlib import Path
import select
import socket
import struct
import time
from radar_config import PC_IP, DCA_IP

parser=argparse.ArgumentParser()
parser.add_argument('output', type=Path)
parser.add_argument('--expected-bytes', type=int, default=1048576)
parser.add_argument('--timeout', type=float, default=40)
parser.add_argument('--source', default='real IWR6843AOP ADC via DCA1000; internal test source disabled in Studio',
                    help='Provenance label written to the report (use SYNTHETIC... for test-source runs)')
args=parser.parse_args()
args.output.parent.mkdir(parents=True, exist_ok=True)
if args.output.exists():
    raise SystemExit(f'Refusing to overwrite {args.output}')
control=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
data=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
control.bind((PC_IP,4096))
data.setsockopt(socket.SOL_SOCKET,socket.SO_RCVBUF,8*1024*1024)
data.bind((PC_IP,4098))
control.settimeout(2)

def command(code):
    request=struct.pack('<HHHH',0xA55A,code,0,0xEEAA)
    control.sendto(request,(DCA_IP,4096))
    deadline=time.monotonic()+2
    while time.monotonic()<deadline:
        reply,remote=control.recvfrom(2048)
        if remote[0]!=DCA_IP or len(reply)!=8:
            continue
        header,returned,status,footer=struct.unpack('<HHHH',reply)
        if header==0xA55A and footer==0xEEAA and returned==code:
            if status and code!=14:
                raise RuntimeError(f'DCA command {code:#x} failed: {status}')
            return status
    raise TimeoutError(f'No DCA1000 acknowledgement for {code:#x}')

packets={}
duplicates=0
out_of_order=0
last_sequence=None
control_events=[]
start=time.monotonic()
trailing_packets=0

def take(packet, remote):
    """Store one DCA data packet (uint32 seq, uint48 byte offset, payload)."""
    global duplicates, out_of_order, last_sequence
    if remote[0]!=DCA_IP or len(packet)<10:
        return False
    sequence=struct.unpack_from('<I',packet)[0]
    offset=int.from_bytes(packet[4:10],'little')
    if sequence in packets:
        duplicates+=1
        return False
    if last_sequence is not None and sequence<last_sequence:
        out_of_order+=1
    last_sequence=sequence
    packets[sequence]=(offset,packet[10:])
    return True

try:
    command(9)
    command(5)
    print('RECORDER_READY: DCA1000 acknowledged START; waiting for real radar frames.',flush=True)
    last_data=None
    while time.monotonic()-start < args.timeout:
        readable,_,_=select.select([data,control],[],[],0.2)
        if control in readable:
            event,remote=control.recvfrom(2048)
            if remote[0]==DCA_IP:
                entry={'elapsed_seconds':round(time.monotonic()-start,3),'hex':event.hex()}
                if len(event)==8:
                    header,code,status,footer=struct.unpack('<HHHH',event)
                    entry.update(command=code,status=status)
                control_events.append(entry)
                print('DCA_CONTROL_EVENT: '+json.dumps(entry),flush=True)
        if data in readable:
            packet,remote=data.recvfrom(65535)
            if take(packet,remote):
                last_data=time.monotonic()
        if last_data is not None and time.monotonic()-last_data>1:
            break
finally:
    try:
        command(6)
        # The DCA1000 sends only full 1456-byte payloads while recording and flushes the
        # final partial packet on RECORD_STOP, so keep the data port open briefly.
        drain_end=time.monotonic()+1.5
        while time.monotonic()<drain_end:
            readable,_,_=select.select([data],[],[],0.1)
            if data in readable:
                packet,remote=data.recvfrom(65535)
                if take(packet,remote):
                    trailing_packets+=1
    finally:
        control.close()
        data.close()

ordered=sorted(packets.items(),key=lambda item:item[1][0])
gaps=[]
position=0
payload_chunks=[]
for sequence,(offset,payload) in ordered:
    if offset!=position:
        gaps.append({'expected_offset':position,'received_offset':offset,'sequence':sequence})
    payload_chunks.append(payload)
    position=offset+len(payload)
payload=b''.join(payload_chunks)
sequences=sorted(packets)
missing_sequences=[]
if sequences:
    missing_sequences=sorted(set(range(sequences[0],sequences[-1]+1))-set(sequences))
complete=(len(payload)==args.expected_bytes and not gaps and not missing_sequences and bool(sequences) and sequences[0]==1)
report={
    'source':args.source,
    'payload_bytes':len(payload),'expected_bytes':args.expected_bytes,
    'packets':len(packets),'first_sequence':sequences[0] if sequences else None,
    'last_sequence':sequences[-1] if sequences else None,
    'duplicates':duplicates,'out_of_order_arrivals':out_of_order,
    'missing_sequences':missing_sequences,'byte_offset_gaps':gaps,
    'complete':complete,'elapsed_seconds':round(time.monotonic()-start,3),
    'control_events':control_events,
    'packets_after_stop':trailing_packets,
    'packet_layout':'uint32 LE sequence, uint48 LE byte offset, ADC payload',
}
args.output.with_suffix('.capture.json').write_text(json.dumps(report,indent=2))
if payload:
    args.output.write_bytes(payload)
print(json.dumps(report,indent=2),flush=True)
if not complete:
    raise SystemExit('Capture is incomplete; do not use it for a validated target result.')
