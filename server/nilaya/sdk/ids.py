# SPDX-License-Identifier: MIT
"""Row ids: time-ordered UUIDs (version 7, RFC 9562) for every row that can be shared or sent to another server.

New rows sort by creation time and index well; ids copied from v2 (version 4) stay as they were. Python 3.14 has
uuid.uuid7; this is the same layout for 3.12.
"""

import os
import time
import uuid


def uuid7() -> uuid.UUID:
    ms = time.time_ns() // 1_000_000
    rand = int.from_bytes(os.urandom(10), "big")
    value = (ms & 0xFFFF_FFFF_FFFF) << 80       # 48 bits of Unix milliseconds
    value |= 0x7 << 76                           # version 7
    value |= ((rand >> 62) & 0xFFF) << 64        # 12 random bits
    value |= 0b10 << 62                          # the RFC 9562 variant
    value |= rand & 0x3FFF_FFFF_FFFF_FFFF        # 62 random bits
    return uuid.UUID(int=value)
