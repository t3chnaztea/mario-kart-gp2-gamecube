"""Reconstruct the game's verified best-fit allocator from register observations."""


class HeapLedger:
    def __init__(self):
        self.heaps = {}
        self.ends = {}
        self.payloads = {}
        self.handles = {}
        self.live = {}
        self.total = 0
        self.peak = 0
        self.minimum_free = {}

    def create(self, handle, descriptor, start, capacity):
        if descriptor in self.heaps or handle in self.handles or capacity < 64:
            raise ValueError('unsupported heap recreation or invalid capacity')
        self.heaps[descriptor] = {start: capacity}
        self.ends[descriptor] = {start + capacity: start}
        self.payloads[descriptor] = capacity - 32
        self.handles[handle] = descriptor
        self.minimum_free[descriptor] = capacity - 32

    def allocate(self, descriptor, pointer, requested):
        """OSAllocFromHeap rounds into r8, then keeps fragments >=64 bytes."""
        cells = self.heaps[descriptor]
        start = pointer - 32
        if pointer in self.live or start not in cells or requested < 64 or requested % 32:
            raise ValueError('allocation does not match the observed free list')
        available = cells.pop(start)
        ends = self.ends[descriptor]
        del ends[start + available]
        if requested > available:
            raise ValueError('allocation exceeds its free cell')
        charged = available if available - requested < 64 else requested
        if charged < available:
            cells[start + charged] = available - charged
            ends[start + available] = start + charged
            self.payloads[descriptor] -= charged
        else:
            self.payloads[descriptor] -= charged - 32
        self.live[pointer] = (descriptor, charged)
        self.total += charged
        self.peak = max(self.peak, self.total)
        payload = self.payloads[descriptor]
        self.minimum_free[descriptor] = min(self.minimum_free[descriptor], payload)
        return charged, payload

    def free(self, handle, pointer):
        if not pointer:
            return
        descriptor, allocated = self.live.pop(pointer)
        if self.handles[handle] != descriptor:
            raise ValueError('pointer freed to the wrong heap')
        cells = self.heaps[descriptor]
        ends = self.ends[descriptor]
        start = pointer - 32
        charged = allocated
        self.payloads[descriptor] += allocated - 32
        if start in ends:
            previous = ends.pop(start)
            charged += cells.pop(previous)
            start = previous
            self.payloads[descriptor] += 32
        following = start + charged
        if following in cells:
            length = cells.pop(following)
            del ends[following + length]
            charged += length
            self.payloads[descriptor] += 32
        cells[start] = charged
        ends[start + charged] = start
        self.total -= allocated
