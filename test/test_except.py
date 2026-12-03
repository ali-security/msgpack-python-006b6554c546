#!/usr/bin/env python

from pytest import raises
from msgpack import packb, unpackb, Unpacker, FormatError, StackError, OutOfData

import datetime
import sys


class DummyException(Exception):
    pass


def test_raise_on_find_unsupported_value():
    with raises(TypeError):
        packb(datetime.datetime.now())


def test_raise_from_object_hook():
    def hook(obj):
        raise DummyException

    raises(DummyException, unpackb, packb({}), object_hook=hook)
    raises(DummyException, unpackb, packb({"fizz": "buzz"}), object_hook=hook)
    raises(DummyException, unpackb, packb({"fizz": "buzz"}), object_pairs_hook=hook)
    raises(DummyException, unpackb, packb({"fizz": {"buzz": "spam"}}), object_hook=hook)
    raises(
        DummyException,
        unpackb,
        packb({"fizz": {"buzz": "spam"}}),
        object_pairs_hook=hook,
    )

    up = Unpacker(object_hook=hook)

    def up_unpack(x):
        up.feed(x)
        return up.unpack()

    raises(DummyException, up_unpack, packb({}))
    raises(DummyException, up_unpack, packb({"fizz": "buzz"}))
    raises(DummyException, up_unpack, packb({"fizz": "buzz"}))
    raises(DummyException, up_unpack, packb({"fizz": {"buzz": "spam"}}))
    raises(
        DummyException,
        up_unpack,
        packb({"fizz": {"buzz": "spam"}}),
    )


def test_invalidvalue():
    incomplete = b"\xd9\x97#DL_"  # raw8 - length=0x97
    with raises(ValueError):
        unpackb(incomplete)

    with raises(OutOfData):
        unpacker = Unpacker()
        unpacker.feed(incomplete)
        unpacker.unpack()

    with raises(FormatError):
        unpackb(b"\xc1")  # (undefined tag)

    with raises(FormatError):
        unpackb(b"\x91\xc1")  # fixarray(len=1) [ (undefined tag) ]

    with raises(StackError):
        unpackb(b"\x91" * 3000)  # nested fixarray(len=1)


def test_strict_map_key():
    valid = {"unicode": 1, b"bytes": 2}
    packed = packb(valid, use_bin_type=True)
    assert valid == unpackb(packed, raw=False, strict_map_key=True)

    invalid = {42: 1}
    packed = packb(invalid, use_bin_type=True)
    with raises(ValueError):
        unpackb(packed, raw=False, strict_map_key=True)


def test_unpacker_should_not_crash_after_exception():
    up = Unpacker()  # default: strict_map_key=True
    up.feed(b"\x83\x73\xc4\x00")  # fixmap(3): int key (rejected) + empty bin8
    try:
        up.unpack()  # ValueError: int is not allowed for map key ...
    except Exception:
        pass
    up.skip()  # SIGSEGV (resumes from a corrupt parser context)


def test_hook_exception_does_not_release_map_key_twice():
    for kwarg in ("object_hook", "object_pairs_hook"):
        captured = []

        def hook(obj):
            captured.append(list(obj.items()) if isinstance(obj, dict) else list(obj))
            raise DummyException

        with raises(DummyException):
            unpackb(packb({b"fizz": b"buzz"}, use_bin_type=True), **{kwarg: hook})
        ((key, value),) = captured[0]
        assert key == b"fizz"
        assert value == b"buzz"
        # key and value are referenced the same way; an extra release of the
        # pending map key on the error path would leave key one reference short.
        assert sys.getrefcount(key) == sys.getrefcount(value)


def test_unpacker_skip_error_does_not_release_unowned_objects():
    # fixarray(1)[fixarray(1)[(undefined tag)]] and
    # fixmap(1){fixmap(0): (undefined tag)}
    for data in (b"\x91\x91\xc1", b"\x81\x80\xc1"):
        up = Unpacker()
        up.feed(packb([[1]]))
        obj = up.unpack()
        inner = obj[0]
        refcnt = sys.getrefcount(inner)
        up.feed(data)
        with raises(FormatError):
            up.skip()
        # skip() never owns objects left over from the previous unpack();
        # cleaning up after the error must not release them.
        assert sys.getrefcount(inner) == refcnt
        assert obj == [[1]]
