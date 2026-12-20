"""Render the silent demo video from the real recorded demo output.

Input:  demo-out/demo-log.jsonl  (written by scripts/demo.py: every command and every line it printed)
Output: demo-out/shieldstamp-demo.mp4 (1920x1080, captions burned in, no audio)
        demo-out/captions.srt     (the same captions with timings, for the narration)

Terminal text is shown exactly as the programs printed it. The only cut is the wait
for extra blocks, which is replaced by a card that says "fast-forward".
"""

import json
import re
import shutil
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "demo-out"
FR = OUT / "frames"
W, H = 1920, 1080
MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
MONO_B = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"
SANS = "/usr/share/fonts/opentype/inter/Inter-Regular.otf"
SANS_B = "/usr/share/fonts/opentype/inter/Inter-Bold.otf"
SANS_SB = "/usr/share/fonts/opentype/inter/Inter-SemiBold.otf"

BG, PANEL, LINE = (14, 16, 20), (22, 25, 32), (40, 45, 56)
TEXT, MUTED, GOLD = (230, 233, 240), (135, 144, 162), (244, 183, 40)
GREEN, RED, BLUE = (80, 200, 140), (240, 95, 95), (115, 170, 255)

f_mono = ImageFont.truetype(MONO, 20)
f_mono_b = ImageFont.truetype(MONO_B, 20)
f_title = ImageFont.truetype(SANS_B, 30)
f_head = ImageFont.truetype(SANS_SB, 24)
f_cap = ImageFont.truetype(SANS_SB, 34)
f_big = ImageFont.truetype(SANS_B, 72)
f_card = ImageFont.truetype(SANS, 36)
f_card_s = ImageFont.truetype(SANS, 28)

TERM_X, TERM_Y, TERM_W, TERM_H = 40, 110, W - 80, 760
LINE_H = 26
MAX_LINES = (TERM_H - 30) // LINE_H

# (scene number, regex on a line, caption). Each fires once, in order.
CAPTIONS = [
    ("1", r"^\$ ls -l", "A researcher has a thesis draft, results and analysis code, and wants proof they existed today."),
    ("1", r"hashed  thesis", "Every line of every file gets its own salt. Lines form a tree per file; files form one batch tree."),
    ("1", r"fresh Orchard account", "A fresh Orchard account receives the stamp, so its viewing key can open this one note only."),
    ("1", r"encrypted memo:", "The batch root goes into the encrypted memo of one shielded Orchard-to-Orchard transaction."),
    ("1", r"mined in block", "The transaction is mined. One receipt per file is written; no file leaves the laptop."),
    ("2", r"PUBLIC VIEW", "Any other node sees no transparent parts, no amounts and no readable memo: only two Orchard actions."),
    ("3", r"^\$ ls", "Later, the researcher gives a reviewer one file and its receipt. Nothing else."),
    ("3", r"transaction on chain", "The reviewer uses their own node. The txid is recomputed from the raw bytes with librustzcash."),
    ("3", r"encrypted memo", "The disclosed viewing key decrypts the memo, which commits to this file."),
    ("3", r"^VERIFIED", "Verified: the draft existed before the Build Weekend deadline. The other two files stay private."),
    ("4", r"^the reviewer of a paper", "The highlight: prove one sentence and keep the rest of the thesis secret."),
    ("4", r"^EXCERPT", "The excerpt holds only line 3, its own salt and its Merkle path. No other line, no file hash."),
    ("4", r"disclosed lines", "The reviewer checks that exactly this line, at this position, was in the stamped file."),
    ("4", r"^VERIFIED", "Verified on chain. The hidden lines cannot even be guessed, because each has a secret salt."),
    ("5", r"^edit: the result", "Now someone changes one number in the draft…"),
    ("5", r"^NOT VERIFIED", "…and the file no longer matches what was sealed on chain."),
    ("5", r"^edit: a forged", "A forged receipt tries to claim an earlier date."),
    ("5", r"receipt height/time wrong", "The block on the reviewer's own node decides the date, not the receipt."),
    ("6", r"^\$ python3 -m json.tool", "The receipt: salts, a Merkle path, the txid and a viewing key for one note. No spending key."),
    ("7", r"^\$ python3 -m unittest", "37 unit tests, including a real regtest transaction replayed through librustzcash and orchard."),
]


def color(line):
    if line.startswith("$ "):
        return BLUE, True
    if line.startswith("edit:"):
        return GOLD, False
    if "✗" in line or line.startswith("NOT VERIFIED"):
        return RED, "NOT VERIFIED" in line
    if "✓" in line or line.startswith("VERIFIED") or line.strip() == "OK":
        return GREEN, line.startswith("VERIFIED") or line.strip() == "OK"
    if "encrypted memo:" in line or "merkle root" in line or "mined in block" in line:
        return GOLD, False
    if "not visible" in line or "unreadable" in line:
        return GOLD, False
    return TEXT, False


def wrap(text, font, width):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if font.getlength(t) <= width:
            cur = t
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    return lines


def frame_term(scene, lines, caption):
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    d.text((40, 30), "ShieldStamp", font=f_title, fill=GOLD)
    d.text((40 + f_title.getlength("ShieldStamp") + 24, 36), scene, font=f_head, fill=TEXT)
    d.text((W - 40, 36), "real zcashd v6.20 regtest · test coins only", font=f_head, fill=MUTED, anchor="ra")
    d.rounded_rectangle((TERM_X, TERM_Y, TERM_X + TERM_W, TERM_Y + TERM_H), 14, fill=PANEL, outline=LINE)
    shown = lines[-MAX_LINES:]
    y = TERM_Y + 16
    for ln in shown:
        col, bold = color(ln)
        txt = ln if f_mono.getlength(ln) < TERM_W - 40 else ln[: int((TERM_W - 40) / f_mono.getlength("x")) - 1] + "…"
        d.text((TERM_X + 20, y), txt, font=f_mono_b if bold else f_mono, fill=col)
        y += LINE_H
    if caption:
        cl = wrap(caption, f_cap, W - 200)
        cy = TERM_Y + TERM_H + 30 + (2 - len(cl)) * 22
        for c in cl:
            d.text((W // 2, cy), c, font=f_cap, fill=TEXT, anchor="ma")
            cy += 46
    return im


def frame_card(title, body, foot=""):
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    y = 260
    for t in wrap(title, f_big, W - 300):
        d.text((W // 2, y), t, font=f_big, fill=GOLD, anchor="ma")
        y += 90
    y += 40
    for para in body:
        for t in wrap(para, f_card, W - 400):
            d.text((W // 2, y), t, font=f_card, fill=TEXT, anchor="ma")
            y += 52
        y += 18
    if foot:
        d.text((W // 2, H - 110), foot, font=f_card_s, fill=MUTED, anchor="ma")
    return im


def srt_time(s):
    ms = int(round(s * 1000))
    return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"


def main():
    events = [json.loads(line) for line in (OUT / "demo-log.jsonl").read_text().splitlines()]
    shutil.rmtree(FR, ignore_errors=True)
    FR.mkdir(parents=True)
    shots = []  # (image, seconds)
    subs = []   # (start, end, text)

    caption_of = []

    def add(img, secs, cap=None):
        shots.append((img, secs))
        caption_of.append(cap)

    add(frame_card("ShieldStamp", [
        "Private timestamps for research on Zcash.",
        "Prove a file, or one line of it, existed before a date without publishing the file, its hash or who you are.",
    ], "Zcash Build Weekend · Category III, Records & Verification"), 7, None)

    caps = list(CAPTIONS)
    scene_title, scene_no, lines, caption = "", "", [], ""
    pending = 0.0  # caption dwell deferred to the end of a command's output

    def flush_hold(extra=1.2):
        nonlocal pending
        if shots and lines:
            img, secs = shots[-1]
            shots[-1] = (img, secs + max(pending, extra))
        pending = 0.0

    for ev in events:
        k, text = ev["kind"], ev["text"]
        if k in ("scene", "wait", "cmd", "note"):
            flush_hold()
        if k == "scene":
            scene_title, scene_no, lines, caption = text, text.split(".")[0], [], ""
            continue
        if k == "wait":
            add(frame_card("Fast-forward", [text.replace("fast-forward: ", "").capitalize()],
                           "The waiting itself is cut from this video"), 3, None)
            continue
        new_cap = None
        for c in caps:
            if c[0] == scene_no and re.search(c[1], text):
                new_cap = c
                break
        dwell = 0.0
        if new_cap:
            caps.remove(new_cap)
            caption = new_cap[2]
            dwell = 1.8 + len(caption) / 32
        lines.append(text)
        if k == "cmd":
            add(frame_term(scene_title, lines, caption), 1.5, caption)
            pending = dwell
        elif k == "note":
            add(frame_term(scene_title, lines, caption), max(dwell, 2.0), caption)
        else:
            add(frame_term(scene_title, lines, caption), dwell or 0.2, caption)
    flush_hold()

    add(frame_card("What Zcash gives this", [
        "Encrypted Orchard memos: the commitment is on chain, but nobody can read it.",
        "No public trace: no addresses, amounts or links to the researcher.",
        "A consensus clock: block height and time on the verifier's own node.",
    ], "Code, README and AI-use disclosure: link in this post"), 9, None)

    # collapse into concat list; captions timeline
    t = 0.0
    lst = []
    last_caption = None
    for i, (img, secs) in enumerate(shots):
        p = FR / f"{i:04}.png"
        img.save(p)
        lst.append(f"file '{p}'\nduration {secs}")
        t += secs
    lst.append(f"file '{FR / f'{len(shots) - 1:04}.png'}'")
    (FR / "list.txt").write_text("\n".join(lst) + "\n")
    # captions.srt: one entry per caption, from when it appears until it changes
    t, subs, cur, cur_t = 0.0, [], None, 0.0
    for (img, secs), cap in zip(shots, caption_of):
        if cap != cur:
            if cur:
                subs.append((cur_t, t, cur))
            cur, cur_t = cap, t
        t += secs
    if cur:
        subs.append((cur_t, t, cur))
    (OUT / "captions.srt").write_text("".join(
        f"{i}\n{srt_time(a)} --> {srt_time(b)}\n{c}\n\n" for i, (a, b, c) in enumerate(subs, 1)))
    out = OUT / "shieldstamp-demo.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(FR / "list.txt"),
                    "-vf", "fps=12,format=yuv420p", "-c:v", "libx264", "-preset", "slow", "-crf", "24",
                    "-tune", "stillimage", "-movflags", "+faststart", str(out)], check=True)
    total = sum(s for _, s in shots)
    print(f"{out} {out.stat().st_size / 1e6:.1f} MB, {total:.1f} s, {len(shots)} shots")


if __name__ == "__main__":
    main()
