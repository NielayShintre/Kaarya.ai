"""Fetch CC0 Open Peeps characters from DiceBear and compose Kaarya.ai local SVGs.

All generated assets are stored locally under src/assets/illustrations/ so zero
runtime hotlinking occurs. Open Peeps is released under CC0 1.0 Public Domain
by Pablo Stanley (via DiceBear 9.x).
"""
from __future__ import annotations

import re
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
ILLUS_DIR = ROOT / "src" / "assets" / "illustrations"
CHAR_DIR = ILLUS_DIR / "characters"
SCENE_DIR = ILLUS_DIR / "scenes"
ANIM_DIR = ILLUS_DIR / "animations"

CHARACTERS: dict[str, dict[str, str]] = {
    "plumber": {
        "seed": "VikramKarigar04",
        "skinColor": "d08b5b",
        "clothingColor": "c47b53",
        "head": "short1",
        "face": "smile",
        "facialHair": "moustache1",
        "facialHairProbability": "100",
        "accessoriesProbability": "0",
    },
    "business-owner": {
        "seed": "SureshOwner02",
        "skinColor": "ae5d29",
        "clothingColor": "272824",
        "head": "medium1",
        "face": "calm",
        "accessories": "glasses",
        "accessoriesProbability": "100",
        "facialHairProbability": "0",
    },
    "customer": {
        "seed": "RahulCustomer07",
        "skinColor": "edb98a",
        "clothingColor": "a5b59a",
        "head": "short3",
        "face": "smileBig",
        "accessoriesProbability": "0",
        "facialHairProbability": "0",
    },
    "receptionist": {
        "seed": "AparnaDesk09",
        "skinColor": "d08b5b",
        "clothingColor": "88769c",
        "head": "long",
        "face": "smile",
        "accessoriesProbability": "0",
        "facialHairProbability": "0",
    },
}


def _recolor_ink(svg: str) -> str:
    return (
        svg.replace("#000000", "#272824")
        .replace('"#000"', '"#272824"')
        .replace("#ffffff", "#F8F6F1")
        .replace("#FFFFFF", "#F8F6F1")
        .replace('"#fff"', '"#F8F6F1"')
    )


def _extract_inner_svg(svg: str, prefix: str) -> str:
    # Strip outer <svg ...>...</svg> and <metadata>...</metadata>, namespace mask IDs
    inner = re.sub(r"^<svg[^>]*>", "", svg.strip())
    inner = re.sub(r"</svg>\s*$", "", inner)
    inner = re.sub(r"<metadata[^>]*>.*?</metadata>", "", inner, flags=re.DOTALL)
    # Namespace any mask/clip ids so multiple embedded SVGs never collide
    ids = set(re.findall(r'id="([^"]+)"', inner))
    for old_id in ids:
        new_id = f"{prefix}-{old_id}"
        inner = inner.replace(f'id="{old_id}"', f'id="{new_id}"')
        inner = inner.replace(f"url(#{old_id})", f"url(#{new_id})")
    return inner


def fetch_characters() -> dict[str, str]:
    CHAR_DIR.mkdir(parents=True, exist_ok=True)
    result: dict[str, str] = {}
    with httpx.Client(timeout=20.0, follow_redirects=True) as client:
        for name, params in CHARACTERS.items():
            query = {**params, "backgroundColor": "transparent"}
            resp = client.get("https://api.dicebear.com/9.x/open-peeps/svg", params=query)
            resp.raise_for_status()
            svg = _recolor_ink(resp.text)
            (CHAR_DIR / f"{name}.svg").write_text(svg, encoding="utf-8")
            result[name] = _extract_inner_svg(svg, prefix=f"op-{name}")
            print(f"Fetched character: {name}.svg ({len(svg)} bytes)")
    return result


def build_scenes(chars: dict[str, str]) -> None:
    SCENE_DIR.mkdir(parents=True, exist_ok=True)

    # 1. voice-booking.svg: Plumber + smartphone with voice waves + wrench over organic Sand/Lavender pebbles
    voice_booking = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 360 240" fill="none">
  <path d="M44 176C22 142 36 74 88 48C144 20 232 24 276 62C318 98 326 168 282 198C236 230 74 224 44 176Z" fill="#EAE1D4"/>
  <path d="M234 42C264 26 312 42 322 76C332 110 296 142 260 132C224 122 204 58 234 42Z" fill="#88769C" fill-opacity="0.24"/>
  <path d="M44 188C28 164 46 130 76 134C104 138 112 182 88 198C68 210 54 204 44 188Z" fill="#A5B59A" fill-opacity="0.38"/>
  <svg x="48" y="22" width="190" height="190" viewBox="0 0 704 704">{chars["plumber"]}</svg>
  <!-- Smartphone & Live Voice Wave Card -->
  <rect x="228" y="76" width="76" height="122" rx="14" fill="#F8F6F1" stroke="#272824" stroke-width="2.5"/>
  <rect x="237" y="92" width="58" height="84" rx="8" fill="#EAE1D4" stroke="#272824" stroke-width="2"/>
  <rect x="247" y="128" width="5" height="16" rx="2.5" fill="#272824"/>
  <rect x="256" y="118" width="5" height="36" rx="2.5" fill="#C47B53"/>
  <rect x="265" y="112" width="5" height="48" rx="2.5" fill="#272824"/>
  <rect x="274" y="122" width="5" height="28" rx="2.5" fill="#C47B53"/>
  <rect x="283" y="130" width="5" height="12" rx="2.5" fill="#272824"/>
  <circle cx="266" cy="186" r="4" fill="#272824"/>
  <!-- Spoken wave arcs -->
  <path d="M210 118C203 125 203 141 210 148" stroke="#C47B53" stroke-width="2.8" stroke-linecap="round"/>
  <path d="M198 110C188 122 188 144 198 156" stroke="#C47B53" stroke-width="2.5" stroke-linecap="round" stroke-opacity="0.65"/>
  <!-- Plumber Wrench & Toolbox badge -->
  <rect x="40" y="148" width="56" height="42" rx="9" fill="#C47B53" stroke="#272824" stroke-width="2.5"/>
  <path d="M56 148V140C56 137 58 135 61 135H75C78 135 80 137 80 140V148" stroke="#272824" stroke-width="2.5"/>
  <path d="M40 164H96" stroke="#272824" stroke-width="2.2"/>
  <rect x="63" y="160" width="10" height="8" rx="2" fill="#F8F6F1" stroke="#272824" stroke-width="2"/>
  <path d="M36 208H324" stroke="#272824" stroke-width="2.5" stroke-linecap="round"/>
</svg>"""
    (SCENE_DIR / "voice-booking.svg").write_text(voice_booking, encoding="utf-8")

    # 2. job-assignment.svg: Owner assigning a job card to technician
    job_assignment = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 360 240" fill="none">
  <path d="M36 168C24 126 52 54 114 40C178 26 266 36 306 86C342 130 318 196 254 206C190 216 54 216 36 168Z" fill="#EAE1D4"/>
  <circle cx="290" cy="64" r="28" fill="#A5B59A" fill-opacity="0.35"/>
  <svg x="22" y="28" width="166" height="166" viewBox="0 0 704 704">{chars["business-owner"]}</svg>
  <svg x="172" y="28" width="166" height="166" viewBox="0 0 704 704">{chars["plumber"]}</svg>
  <!-- Assignment pill bridging owner and plumber -->
  <rect x="132" y="148" width="98" height="44" rx="12" fill="#F8F6F1" stroke="#272824" stroke-width="2.5"/>
  <circle cx="152" cy="170" r="10" fill="#A5B59A" stroke="#272824" stroke-width="2"/>
  <path d="M148 170L151 173L157 167" stroke="#272824" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
  <path d="M170 164H214M170 176H204" stroke="#272824" stroke-width="2.4" stroke-linecap="round"/>
  <path d="M34 208H326" stroke="#272824" stroke-width="2.5" stroke-linecap="round"/>
</svg>"""
    (SCENE_DIR / "job-assignment.svg").write_text(job_assignment, encoding="utf-8")

    # 3. booking-success.svg: Happy customer + verified Sage confirmation badge
    booking_success = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 360 240" fill="none">
  <path d="M48 164C28 118 58 46 124 38C194 30 278 48 308 104C334 152 292 208 214 210C140 212 72 214 48 164Z" fill="#A5B59A" fill-opacity="0.28"/>
  <path d="M242 36C274 28 312 52 308 86C304 118 262 130 238 106C214 82 214 44 242 36Z" fill="#EAE1D4"/>
  <svg x="60" y="24" width="184" height="184" viewBox="0 0 704 704">{chars["customer"]}</svg>
  <rect x="224" y="68" width="84" height="106" rx="14" fill="#F8F6F1" stroke="#272824" stroke-width="2.5"/>
  <circle cx="266" cy="108" r="20" fill="#A5B59A" stroke="#272824" stroke-width="2.5"/>
  <path d="M256 108L263 115L277 101" stroke="#272824" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round"/>
  <path d="M242 144H290M248 156H284" stroke="#272824" stroke-width="2.4" stroke-linecap="round"/>
  <path d="M38 208H322" stroke="#272824" stroke-width="2.5" stroke-linecap="round"/>
</svg>"""
    (SCENE_DIR / "booking-success.svg").write_text(booking_success, encoding="utf-8")

    # 4. empty-schedule.svg: Calm owner with clean empty schedule board
    empty_schedule = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 360 240" fill="none">
  <path d="M52 170C36 128 66 52 134 42C206 32 284 56 306 112C326 164 282 206 206 208C136 210 70 214 52 170Z" fill="#EAE1D4"/>
  <svg x="38" y="30" width="174" height="174" viewBox="0 0 704 704">{chars["business-owner"]}</svg>
  <rect x="198" y="56" width="110" height="128" rx="14" fill="#F8F6F1" stroke="#272824" stroke-width="2.5"/>
  <rect x="224" y="46" width="58" height="18" rx="6" fill="#C47B53" stroke="#272824" stroke-width="2.2"/>
  <rect x="216" y="84" width="74" height="18" rx="6" stroke="#272824" stroke-width="2" stroke-dasharray="4 4"/>
  <rect x="216" y="112" width="74" height="18" rx="6" stroke="#272824" stroke-width="2" stroke-dasharray="4 4"/>
  <rect x="216" y="140" width="52" height="18" rx="6" fill="#A5B59A" fill-opacity="0.45" stroke="#272824" stroke-width="2"/>
  <path d="M40 208H320" stroke="#272824" stroke-width="2.5" stroke-linecap="round"/>
</svg>"""
    (SCENE_DIR / "empty-schedule.svg").write_text(empty_schedule, encoding="utf-8")

    # 5. attention-required.svg: Receptionist flagging an exception card for owner review
    attention_required = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 360 240" fill="none">
  <path d="M44 166C26 118 60 44 134 38C210 32 288 58 310 116C330 166 284 208 206 210C134 212 64 214 44 166Z" fill="#88769C" fill-opacity="0.18"/>
  <path d="M52 174C38 144 64 114 96 122C126 130 132 176 102 192C76 206 62 196 52 174Z" fill="#EAE1D4"/>
  <svg x="54" y="26" width="178" height="178" viewBox="0 0 704 704">{chars["receptionist"]}</svg>
  <rect x="214" y="64" width="96" height="106" rx="14" fill="#F8F6F1" stroke="#272824" stroke-width="2.5"/>
  <circle cx="262" cy="102" r="20" fill="#C47B53" stroke="#272824" stroke-width="2.5"/>
  <path d="M262 92V104" stroke="#F8F6F1" stroke-width="3" stroke-linecap="round"/>
  <circle cx="262" cy="112" r="2" fill="#F8F6F1"/>
  <path d="M232 138H292M238 150H286" stroke="#272824" stroke-width="2.4" stroke-linecap="round"/>
  <path d="M38 208H322" stroke="#272824" stroke-width="2.5" stroke-linecap="round"/>
</svg>"""
    (SCENE_DIR / "attention-required.svg").write_text(attention_required, encoding="utf-8")


def build_animations() -> None:
    ANIM_DIR.mkdir(parents=True, exist_ok=True)

    listening = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120" fill="none">
  <circle cx="60" cy="60" r="50" fill="#A5B59A" fill-opacity="0.25">
    <animate attributeName="r" values="42;52;42" dur="2.2s" repeatCount="indefinite"/>
    <animate attributeName="fill-opacity" values="0.35;0.14;0.35" dur="2.2s" repeatCount="indefinite"/>
  </circle>
  <circle cx="60" cy="60" r="32" fill="#F8F6F1" stroke="#272824" stroke-width="2.5"/>
  <rect x="52" y="42" width="16" height="26" rx="8" fill="#C47B53" stroke="#272824" stroke-width="2.2"/>
  <path d="M44 58C44 66.8 51.2 74 60 74C68.8 74 76 66.8 76 58" stroke="#272824" stroke-width="2.5" stroke-linecap="round"/>
  <path d="M60 74V82" stroke="#272824" stroke-width="2.5" stroke-linecap="round"/>
</svg>"""
    (ANIM_DIR / "listening.svg").write_text(listening, encoding="utf-8")

    processing = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120" fill="none">
  <circle cx="60" cy="60" r="44" fill="#88769C" fill-opacity="0.18"/>
  <circle cx="60" cy="60" r="34" fill="#F8F6F1" stroke="#272824" stroke-width="2.5"/>
  <circle cx="44" cy="60" r="5" fill="#272824">
    <animate attributeName="cy" values="60;53;60" dur="0.9s" begin="0s" repeatCount="indefinite"/>
  </circle>
  <circle cx="60" cy="60" r="5" fill="#C47B53">
    <animate attributeName="cy" values="60;53;60" dur="0.9s" begin="0.2s" repeatCount="indefinite"/>
  </circle>
  <circle cx="76" cy="60" r="5" fill="#88769C">
    <animate attributeName="cy" values="60;53;60" dur="0.9s" begin="0.4s" repeatCount="indefinite"/>
  </circle>
</svg>"""
    (ANIM_DIR / "processing.svg").write_text(processing, encoding="utf-8")

    booking_confirmed = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120" fill="none">
  <circle cx="60" cy="60" r="48" fill="#A5B59A" fill-opacity="0.3"/>
  <circle cx="60" cy="60" r="34" fill="#A5B59A" stroke="#272824" stroke-width="2.5"/>
  <path d="M45 61L55 71L76 49" stroke="#272824" stroke-width="4" stroke-linecap="round" stroke-linejoin="round" stroke-dasharray="60" stroke-dashoffset="0">
    <animate attributeName="stroke-dashoffset" from="60" to="0" dur="0.55s" fill="freeze"/>
  </path>
</svg>"""
    (ANIM_DIR / "booking-confirmed.svg").write_text(booking_confirmed, encoding="utf-8")


def main() -> None:
    chars = fetch_characters()
    build_scenes(chars)
    build_animations()
    old = CHAR_DIR / "service-companion.svg"
    if old.exists():
        old.unlink()
        print("Removed legacy service-companion.svg")
    print("All Phase 2 illustrations built successfully.")


if __name__ == "__main__":
    main()
