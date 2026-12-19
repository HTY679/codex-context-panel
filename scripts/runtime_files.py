"""Standard-library imports for the packaged Python feed and macOS installer.

Keep platform startup and lazy imports alongside the ordinary Python modules.
Developer utilities and test harnesses run outside the shipped interpreter.
"""
from pathlib import PurePosixPath

COMMON = frozenset("""
    __future__ _ast_unparse _collections_abc _colorize _compression _opcode_metadata
    _py_abc _py_warnings _pylong _sitebuiltins _strptime _threading_local _weakrefset
    abc annotationlib ast base64 bisect calendar codecs collections contextlib contextvars
    copy copyreg dataclasses datetime dis enum fnmatch functools genericpath glob hashlib
    heapq inspect io ipaddress json keyword linecache locale logging ntpath opcode
    operator os pathlib pkgutil platform posixpath queue re reprlib selectors shlex
    signal site sqlite3 stat string stringprep struct subprocess textwrap threading
    token tokenize traceback types typing uuid warnings weakref zipimport
""".split())
MAC_INSTALL = frozenset('plistlib random shutil tempfile zipfile'.split())
PACKAGES = {'concurrent', 'concurrent/futures', 'importlib', 'urllib'}
SPECIAL = {'concurrent/futures/_base', 'concurrent/futures/thread',
           'urllib/__init__', 'urllib/parse'}
MAC_EXTENSIONS = frozenset("""
    _bisect _blake2 _contextvars _datetime _heapq _json _md5 _opcode _posixsubprocess
    _queue _random _sha1 _sha2 _sha3 _sqlite3 _struct _uuid array binascii fcntl grp
    math pyexpat select unicodedata zlib
""".split())
WIN_RUNTIME = frozenset("""
    python.exe python314.dll python3.dll python314._pth vcruntime140.dll vcruntime140_1.dll
    LICENSE.txt _ctypes.pyd libffi-8.dll _sqlite3.pyd sqlite3.dll _uuid.pyd
    select.pyd _queue.pyd unicodedata.pyd
""".split())


def keep_module(name: str, windows: bool) -> bool:
    p = PurePosixPath(name)
    if p.suffix != ('.pyc' if windows else '.py'):
        return False
    module = p.with_suffix('').as_posix()
    package = module.split('/')[0]
    if package in COMMON or module in SPECIAL:
        return True
    if package == 'encodings':
        # Windows must initialize its locale codec before -X utf8 takes effect.
        return windows or p.stem in {'__init__','aliases','utf_8','utf_8_sig','ascii','latin_1',
                                     'utf_16','utf_16_le','utf_16_be','unicode_escape','idna','punycode'}
    if p.parent.as_posix() in PACKAGES:
        return p.stem == '__init__' or package == 'importlib'
    if windows:
        # CPython 3.14: traceback imports codeop, ctypes imports sysconfig.
        return package in ('ctypes', 'codeop', 'sysconfig')
    return package in MAC_INSTALL or module in ('xml/__init__','xml/parsers/__init__','xml/parsers/expat')
