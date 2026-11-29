"""Stand-ins that record events, so tests never touch the real desktop."""

from server.input import VirtualInput


class FakeDevice:
    def __init__(self, log, name):
        self.log = log
        self.name = name

    def write(self, kind, code, value):
        self.log.append((self.name, kind, code, value))

    def syn(self):
        pass

    def close(self):
        pass


def fake_input():
    log, pasted = [], []

    async def copy(text):
        pasted.append(text)

    virtual = VirtualInput(FakeDevice(log, "kbd"), FakeDevice(log, "mouse"), copy=copy)
    return virtual, log, pasted
