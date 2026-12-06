"""Read Dolphin log-only breakpoint records without changing the game."""
import json
import re
import struct

from g0_heap import HeapLedger
from inspect_image import addr_to_offset, dol_size, parse_dol

BP = re.compile(r'\bBP ([0-9a-fA-F]{8}) .*?\(((?:[0-9a-fA-F]{8}\s*){10})\) LR=')


def summarize(log_path, image, sites, output):
    with image.open('rb') as source:
        source.seek(0x420)
        offset = struct.unpack('>I', source.read(4))[0]
        source.seek(offset)
        head = source.read(0x100)
        source.seek(offset)
        dol = source.read(dol_size(head))
    info = parse_dol(dol)
    ledger = HeapLedger()
    pending_heap = None
    events = failures = 0
    banner = []
    di_commands = {}
    with log_path.open(errors='replace', buffering=1 << 20) as log, output.open('w', buffering=1 << 20) as trace:
        for line in log:
            match = BP.search(line)
            if not match:
                continue
            pc = int(match[1], 16)
            if pc not in sites:
                continue
            event = sites[pc][0]
            if event in ('di_command', 'di_key_setup'):
                args = [int(x, 16) for x in match[2].split()[:3]]
                key = (event, args[0], args[1], args[2])
                di_commands[key] = di_commands.get(key, 0) + 1
                events += 1
                # Every DI event remains in the raw Dolphin log. Keep the
                # decoded allocator trace small; summarize DI repetitions.
                continue
            args = [int(x, 16) for x in match[2].split()[:8]]
            record = {'event': event, 'pc': f'{pc:08x}', 'r3_r10': args[:8]}
            if event == 'heap_entry':
                pending_heap = ((args[0] + 31) & ~31, args[1] & ~31)
            elif event == 'heap_created':
                if pending_heap is None or args[4] != pending_heap[0]:
                    raise ValueError('missing heap-creation entry or unexpected heap start')
                start, end = pending_heap
                capacity = end - start
                ledger.create(args[0], args[2], start, capacity)
                record.update(heap_descriptor=args[2], heap_start=start, heap_capacity=capacity)
                pending_heap = None
            elif event == 'allocation_return':
                if args[4] != args[0] - 32:
                    raise ValueError('allocator register state does not match the return pointer')
                charged, free = ledger.allocate(args[2], args[0], args[5])
                record.update(pointer=args[0], charged_bytes=charged, live_bytes=ledger.total,
                              heap_descriptor=args[2], heap_free_payload_bytes=free)
            elif event == 'free':
                ledger.free(args[0], args[1])
            elif event == 'allocation_failed':
                failures += 1
            elif event in ('OSReport', 'DebugPrintf'):
                offset = addr_to_offset(info, args[0])
                if offset is not None:
                    fmt = dol[offset:offset + 512].split(b'\0')[0].decode('cp932', 'replace')
                    record['format'] = fmt
                    if fmt == 'Memory %d MB\n':
                        banner.append(f'Memory {args[1]} MB')
                    elif fmt == 'Arena : 0x%x - 0x%x\n':
                        banner.append(f'Arena : 0x{args[1]:08x} - 0x{args[2]:08x}')
            trace.write(json.dumps(record) + '\n')
            events += 1
    output.with_name('osinit-banner.txt').write_text('\n'.join(banner) + '\n')
    result = {'traced_events': events, 'observed_peak_charged_bytes': ledger.peak,
              'allocation_failures': failures,
              'observed_minimum_heap_free_payload_bytes': {hex(k): v for k, v in ledger.minimum_free.items()},
              'observed_di_commands': [{'kind': k[0], 'command': hex(k[1]), 'parameter1': hex(k[2]),
                                       'parameter2': hex(k[3]), 'count': count}
                                      for k, count in sorted(di_commands.items())]}
    return result
