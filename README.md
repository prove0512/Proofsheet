# Proofsheet

Burst-aware photo culling for RAW+JPEG shooters (Nikon NEF first; Canon CR2/CR3, Sony ARW, Fuji RAF, Olympus ORF, Panasonic RW2, Pentax PEF, DNG also work).
Left hand on the keyboard, right hand on the mouse. Korean / English UI.

연사 단위로 사진을 고르는 셀렉 앱 (니콘 NEF 중심, 다른 RAW도 지원). 한국어/영어.

## Download
[Releases](../../releases) → `Proofsheet-Windows.zip` or `Proofsheet-Mac.zip`, unzip, run `Proofsheet.exe` / `Proofsheet.app`.

- Windows: SmartScreen may warn ("Unknown publisher") → *More info* → *Run anyway*.
- Mac: the app is not signed → right-click → *Open* the first time. Needs `brew install exiftool`.

## Keys
`A/D` photo (cycles in burst) · `⇧A/⇧D` burst · `F` Pass · `R` Fail · `G` rest → Fail · `W` A/B compare · `S` 100% at AF point · `1–5` rating · `Tab` grid · `I` keys & settings · `H` help

## Develop
```
python -m venv .venv && .venv/bin/pip install -r requirements.txt   # Windows: .venv\Scripts\pip
./run.sh            # Windows: run.bat
python -m pytest -q
```
