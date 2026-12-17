"""What an organiser's logo may be: a PNG or an SVG, small, and nothing that could run.

The presenter window shows the logo with ``<img>``, where an SVG's scripts don't run, and the
server serves it with a Content-Security-Policy that forbids them anyway. These checks are the
third line: an SVG may hold only known shapes, text, gradients and filters, every reference must
point inside the file, and anything else is refused outright rather than cleaned up, so what's
stored is exactly what was uploaded.
"""

import re
import struct
from dataclasses import dataclass
from xml.etree import ElementTree

from glassbowl_server.errors import InvalidInputError

MAX_BYTES = 256 * 1024
MAX_PIXELS = 4096
"""Wider or taller PNGs are refused: a projector needs nothing near it, and a huge image only
costs the presenter's browser memory."""

PNG = "image/png"
SVG = "image/svg+xml"

_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_SVG_NAMESPACE = "{http://www.w3.org/2000/svg}"
_XLINK_NAMESPACE = "{http://www.w3.org/1999/xlink}"
_XML_NAMESPACE = "{http://www.w3.org/XML/1998/namespace}"

_ELEMENTS = frozenset(
    {
        # Structure, text and shapes.
        *("svg", "g", "defs", "symbol", "use", "title", "desc", "metadata", "style"),
        *("path", "rect", "circle", "ellipse", "line", "polyline", "polygon"),
        *("text", "tspan", "textPath"),
        # Paint servers, clipping and masking.
        *("linearGradient", "radialGradient", "stop", "pattern", "clipPath", "mask", "marker"),
        # Filters, without feImage (the one that loads something).
        *("filter", "feBlend", "feColorMatrix", "feComponentTransfer", "feComposite"),
        *("feConvolveMatrix", "feDiffuseLighting", "feDisplacementMap", "feDistantLight"),
        *("feDropShadow", "feFlood", "feFuncA", "feFuncB", "feFuncG", "feFuncR"),
        *("feGaussianBlur", "feMerge", "feMergeNode", "feMorphology", "feOffset"),
        *("fePointLight", "feSpecularLighting", "feSpotLight", "feTile", "feTurbulence"),
    }
)
"""Everything an SVG may contain. No scripts, links, images, foreign content or animation: an
animation can change an attribute after these checks, so it's left out rather than checked."""

_NAMESPACED_ATTRIBUTES = frozenset(
    {f"{_XLINK_NAMESPACE}href", f"{_XML_NAMESPACE}space", f"{_XML_NAMESPACE}lang"}
)
_XML_DECLARATION = re.compile(r"\s*<\?xml\s[^?]*\?>")
_ENCODING = re.compile(r"""encoding\s*=\s*['"]([^'"]*)['"]""")
_LOCAL_HREF = re.compile(r"#[\w.:-]*")
_FUNCTION = re.compile(r"(?<![\w-])([a-z][\w-]*)\(", re.IGNORECASE)
_LOCAL_URL = re.compile(r"""url\(\s*['"]?#""", re.IGNORECASE)
_CSS_FUNCTIONS = frozenset(
    {
        *("url", "rgb", "rgba", "hsl", "hsla", "var", "calc", "min", "max", "clamp"),
        *("translate", "translatex", "translatey", "scale", "scalex", "scaley", "rotate"),
        *("matrix", "skewx", "skewy"),
    }
)
"""CSS functions that only compute; ``url()`` only for a fragment of this same file."""


@dataclass(frozen=True)
class Logo:
    content_type: str
    data: bytes


def check(data: bytes) -> Logo:
    """``data`` as a logo, or ``InvalidInputError`` saying what's wrong with it."""
    if not data:
        raise InvalidInputError("the logo file is empty")
    if len(data) > MAX_BYTES:
        raise InvalidInputError(f"a logo can be at most {MAX_BYTES // 1024} KB")
    if data.startswith(_PNG_SIGNATURE):
        _check_png(data)
        return Logo(PNG, data)
    _check_svg(data)
    return Logo(SVG, data)


def _check_png(data: bytes) -> None:
    # The first chunk is IHDR: length, type, then width and height as big-endian integers.
    if len(data) < 24 or data[12:16] != b"IHDR":  # noqa: PLR2004 - the PNG header's layout
        raise InvalidInputError("this PNG file is damaged")
    width, height = struct.unpack(">II", data[16:24])
    if not (1 <= width <= MAX_PIXELS and 1 <= height <= MAX_PIXELS):
        raise InvalidInputError(f"a logo can be at most {MAX_PIXELS} pixels wide and tall")


def _check_svg(data: bytes) -> None:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise InvalidInputError("a logo has to be a PNG or an SVG file") from None
    _check_prolog(text)
    try:
        root = ElementTree.fromstring(text)
    except ElementTree.ParseError:
        raise InvalidInputError("a logo has to be a PNG or an SVG file") from None
    if root.tag != f"{_SVG_NAMESPACE}svg":
        raise InvalidInputError("a logo has to be a PNG or an SVG file")
    for element in root.iter():
        _check_element(element)


def _check_prolog(text: str) -> None:
    """No document type, no processing instruction, no encoding but UTF-8.

    Entities are how XML files expand or reach outside themselves, a stylesheet instruction
    loads CSS or XSLT, and another declared encoding would make browsers read different bytes
    from the ones checked here."""
    upper = text.upper()
    if "<!DOCTYPE" in upper or "<!ENTITY" in upper:
        raise InvalidInputError("SVG logos can't declare a document type")
    declaration = _XML_DECLARATION.match(text)
    rest = text[declaration.end() :] if declaration else text
    encoding = _ENCODING.search(declaration.group()) if declaration else None
    if encoding and encoding.group(1).lower() not in {"utf-8", "utf8"}:
        raise InvalidInputError("SVG logos have to be saved as UTF-8")
    if "<?" in rest:
        raise InvalidInputError("SVG logos can't contain processing instructions")


def _check_element(element: ElementTree.Element) -> None:
    tag = str(element.tag)
    name = tag.rpartition("}")[2]
    if not tag.startswith(_SVG_NAMESPACE) or name not in _ELEMENTS:
        raise InvalidInputError(f"SVG logos can't contain <{name}>; save it as plain SVG")
    if name == "style":
        if len(element):
            raise InvalidInputError("an SVG logo's <style> can only hold CSS")
        _check_css(element.text or "", stylesheet=True)
    for attribute, value in element.attrib.items():
        if attribute.startswith("{") and attribute not in _NAMESPACED_ATTRIBUTES:
            raise InvalidInputError("SVG logos can't carry editor data; save it as plain SVG")
        local = attribute.rpartition("}")[2]
        if local.lower().startswith("on"):
            raise InvalidInputError("SVG logos can't contain scripts")
        if local == "href" and not _LOCAL_HREF.fullmatch(value.strip()):
            raise InvalidInputError("SVG logos can't link to or load anything from elsewhere")
        _check_css(value, stylesheet=local == "style")


def _check_css(value: str, *, stylesheet: bool) -> None:
    """Attribute values are read as CSS too (``fill="url(...)"``), so each one is checked here.

    Backslashes are refused because CSS escapes would hide a function's name from this check,
    and at-rules because they import, load fonts or change how the rest is read."""
    if "\\" in value or (stylesheet and "@" in value):
        raise InvalidInputError("SVG logos can't load anything from elsewhere")
    for function in _FUNCTION.finditer(value):
        name = function.group(1).lower()
        if name not in _CSS_FUNCTIONS or (
            name == "url" and not _LOCAL_URL.match(value, function.start())
        ):
            raise InvalidInputError("SVG logos can't load anything from elsewhere")
