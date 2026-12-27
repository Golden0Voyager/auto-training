import io
import json
import pathlib


FIX = pathlib.Path(__file__).parent / "fixtures"


def make_text_pdf(lines):
    ops = ["BT", "/F1 12 Tf", "72 720 Td", "14 TL"]
    ops.extend(f"({line}) Tj T*" for line in lines)
    ops.append("ET")
    stream = "\n".join(ops).encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>"
        ),
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream
        + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for index, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{index} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for offset in offsets[1:]:
        out += f"{offset:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref}\n%%EOF\n"
    ).encode()
    return bytes(out)


def make_blank_pdf(pages, width=200, height=100):
    from pypdf import PdfWriter

    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=width, height=height)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


class FakeGarminSource:
    def fetch_activities(self, start_date, end_date):
        return json.loads((FIX / "garmin_activities.json").read_text())

    def fetch_activity_detail(self, activity_id):
        return json.loads((FIX / "garmin_activity_detail.json").read_text())

    def fetch_activity_gear(self, activity_id):
        return [{"uuid": "shoe-uuid-1", "name": "飞影 PB 4.0", "gearType": "Shoes", "primary": True}]

    def fetch_gear(self):
        raw = json.loads((FIX / "garmin_gear.json").read_text())
        return [
            {
                "uuid": item["uuid"],
                "name": item["customMakeModel"],
                "type": item["gearTypeName"],
                "distance_km": round(item["totalDistance"] / 1000, 1),
                "max_distance_km": round(item["maximumMeters"] / 1000, 1),
                "retired": item["retired"],
                "default": item["defaultGear"],
                "raw": item,
            }
            for item in raw
        ]
