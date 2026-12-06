"""Extract visible text from a bounded WordprocessingML package."""

import io
import posixpath
import re
import zipfile
from xml.etree import ElementTree as ET

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
MAX_UNPACKED = 32 * 1024 * 1024
MAX_PARTS = 1000
SKIP = {
    W + name
    for name in (
        "drawing",
        "pict",
        "object",
        "txbxContent",
        "del",
        "moveFrom",
        "altChunk",
        "sym",
    )
}


class DocxLimitError(ValueError):
    pass


def xml_part(archive, name):
    text = archive.read(name).decode("utf-8-sig")
    if re.search(r"<!\s*(?:DOCTYPE|ENTITY)\b", text, re.IGNORECASE):
        raise ValueError("XML declarations are not supported")
    root = ET.fromstring(text)
    stack = [(root, 0)]
    while stack:
        node, depth = stack.pop()
        if depth > 64:
            raise DocxLimitError("DOCX exceeds the XML depth limit")
        stack.extend((child, depth + 1) for child in node)
    return root


def visible_text(node):
    if node.tag in SKIP:
        return ""
    if node.tag == W + "t":
        return node.text or ""
    if node.tag in {W + "br", W + "cr", W + "tab"}:
        return " "
    if node.tag == W + "tr":
        return (
            "\t".join(
                visible_text(child).strip() for child in node if child.tag == W + "tc"
            )
            + "\n"
        )
    text = "".join(visible_text(child) for child in node)
    return text + "\n" if node.tag == W + "p" else text


def read_docx(payload):
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        parts = archive.infolist()
        if (
            len(parts) > MAX_PARTS
            or sum(part.file_size for part in parts) > MAX_UNPACKED
        ):
            raise DocxLimitError("DOCX exceeds the unpacked size limit")
        names = {part.filename for part in parts}
        if len(names) != len(parts) or any(part.flag_bits & 1 for part in parts):
            raise ValueError("Invalid archive")
        content_types = xml_part(archive, "[Content_Types].xml")
        if not any(
            item.get("PartName") == "/word/document.xml"
            and item.get("ContentType")
            == "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
            for item in content_types
        ):
            raise ValueError("Not a DOCX package")
        document = xml_part(archive, "word/document.xml")
        body = document.find(W + "body")
        if document.tag != W + "document" or body is None:
            raise ValueError("Missing document body")
        roots = [body]
        relationships = "word/_rels/document.xml.rels"
        targets = {
            entry.get("Id"): entry.get("Target", "")
            for entry in (
                xml_part(archive, relationships) if relationships in names else ()
            )
            if entry.get("TargetMode") != "External"
        }
        added = set()
        for node in body.iter():
            if node.tag not in {W + "headerReference", W + "footerReference"}:
                continue
            target = targets[node.get(R + "id")]
            path = (
                posixpath.normpath(posixpath.join("word", target))
                if not target.startswith("/")
                else target.lstrip("/")
            )
            if not re.fullmatch(r"word/(?:header|footer)[^/]*\.xml", path):
                raise ValueError("Unsupported header or footer part")
            if path not in added:
                roots.append(xml_part(archive, path))
                added.add(path)
        omitted = any(
            name.startswith(
                ("word/media/", "word/comments", "word/footnotes", "word/endnotes")
            )
            for name in names
        ) or any(node.tag in SKIP for root in roots for node in root.iter())
        text = "\n\n".join(
            chunk for root in roots if (chunk := visible_text(root).strip())
        )
        return text, omitted
