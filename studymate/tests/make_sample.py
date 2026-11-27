import pymupdf as fitz, sys
def make(path):
    d = fitz.open()
    p = d.new_page()
    p.insert_text((72, 80), "Chapter 1 Microprocessor Basics", fontsize=22, fontname="hebo")
    p.insert_text((72, 120), "1.1 What is a microprocessor", fontsize=16, fontname="hebo")
    body = ["A microprocessor is a programmable integrated circuit that executes instructions fetched from memory.",
            "The clock frequency is related to the period by f = 1 / T and determines instruction throughput.",
            "The Arithmetic Logic Unit is the part that performs arithmetic and logical operations on data."]
    y = 145
    for b in body: p.insert_text((72, y), b, fontsize=11); y += 18
    for i, lab in enumerate(["Fetch", "Decode", "Execute"]):
        r = fitz.Rect(80 + i*150, 260, 180 + i*150, 310); p.draw_rect(r, color=(0, 0, 0), width=1.5); p.insert_text((95 + i*150, 290), lab, fontsize=12)
        if i < 2: p.draw_line((180 + i*150, 285), (230 + i*150, 285), width=1.5)
    p.draw_rect(fitz.Rect(70, 245, 540, 330), color=(0.2, 0.2, 0.7), width=1)
    p.insert_text((150, 350), "Figure 1: Instruction cycle of a simple processor", fontsize=10)
    x0, y0 = 72, 400
    for r in range(4):
        for c in range(3):
            rc = fitz.Rect(x0 + c*120, y0 + r*24, x0 + (c+1)*120, y0 + (r+1)*24); p.draw_rect(rc, color=(0, 0, 0), width=1)
            p.insert_text((rc.x0 + 6, rc.y0 + 16), ["Chip", "Bits", "Year"][c] if r == 0 else [["8085", "8", "1976"], ["8086", "16", "1978"], ["80386", "32", "1985"]][r-1][c], fontsize=10)
    p.insert_text((100, 510), "Table 1: Comparison of Intel processors", fontsize=10)
    p2 = d.new_page()
    p2.insert_text((72, 80), "Chapter 2 Assembly Language", fontsize=22, fontname="hebo")
    y = 120
    for s in ["An assembler is a program that translates assembly language into machine code instructions.",
              "A register is a small fast storage location inside the processor used to hold operands.",
              "Immediate addressing mode places the operand directly inside the instruction itself."]:
        p2.insert_text((72, y), s, fontsize=11); y += 18
    pm = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 300, 160), False); pm.set_rect(pm.irect, (200, 220, 255))
    p2.insert_image(fitz.Rect(100, 200, 400, 360), pixmap=pm)
    p2.insert_text((120, 380), "Figure 2: Register block of the CPU", fontsize=10)
    d.save(path); d.close()

def make_paper(lines, pages=1):
    """Digital exam paper from a list of text lines."""
    d = fitz.open(); p = d.new_page(); y = 60
    for ln in lines:
        p.insert_text((60, y), ln, fontsize=11); y += 18
    b = d.tobytes(); d.close(); return b

def make_scanned_png(lines):
    """Rasterised paper (no text layer) for the OCR path."""
    d = fitz.open(); p = d.new_page(); y = 80
    for ln in lines: p.insert_text((60, y), ln, fontsize=16); y += 30
    png = p.get_pixmap(dpi=200).tobytes("png"); d.close(); return png

if __name__ == "__main__": make(sys.argv[1])
