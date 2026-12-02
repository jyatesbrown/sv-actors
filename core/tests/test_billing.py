import pytest

from sv_core.billing import Ledger, units


def test_units():
    assert units(0, 1000) == 0
    assert units(1, 1000) == 1
    assert units(1000, 1000) == 1
    assert units(1001, 1000) == 2


@pytest.mark.asyncio
async def test_ledger_charges_only_on_commit():
    calls = []

    async def charge(event_name, count):
        calls.append((event_name, count))

    ledger = Ledger(charge_fn=charge)
    ledger.add("file-inspected")
    ledger.add("rows-converted", 3)
    ledger.add("rows-converted", 2)
    ledger.add("nothing", 0)
    assert calls == []
    await ledger.commit()
    assert sorted(calls) == [("file-inspected", 1), ("rows-converted", 5)]
    await ledger.commit()
    assert len(calls) == 2


def test_discard():
    ledger = Ledger(charge_fn=None)
    ledger.add("x")
    ledger.discard()
    assert ledger.pending == {}
