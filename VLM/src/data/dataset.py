"""데이터셋(zip) 전용 로더.

- zip 안 한글 파일명이 `#Uc601...` 형태로 저장돼 있어서 복원하며 푼다.
- 폴더/CSV 이름이 바뀌면 아래 상수만 고치면 된다.
"""
from __future__ import annotations

import re
import shutil
import zipfile
from pathlib import Path
from typing import Union

import pandas as pd

VIDEO_DIR_1 = "01_영상광고_위험고지 캡처"
VIDEO_DIR_3 = "03_영상광고 추가 50 (51~100)"
AD_DIR = "02_광고물 데이터셋(53)"
AD_LIST_CSV = "광고물53_목록.csv"
VIDEO_GT_COLUMN = {VIDEO_DIR_1: "고지 내용·심의번호", VIDEO_DIR_3: "심의·심사필(OCR)"}


def decode_name(s: str) -> str:
    return re.sub(r"#U([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), s)


def unzip_decoded(zip_path: Union[str, Path], out_dir: Union[str, Path]) -> bool:
    """한글 파일명을 복원하며 압축을 푼다. 이미 풀려 있으면 건너뛰고 False를 반환."""
    out_dir = Path(out_dir)
    if out_dir.exists() and any(out_dir.iterdir()):
        return False
    with zipfile.ZipFile(zip_path) as z:
        for info in z.infolist():
            if info.is_dir():
                continue
            rel = Path(*[decode_name(p) for p in Path(info.filename).parts])
            dst = out_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as src, open(dst, "wb") as f:
                shutil.copyfileobj(src, f)
    return True


def _read_csv(path: Path) -> pd.DataFrame:
    return pd.read_csv(path, encoding="utf-8-sig")


def load_video_index(data_dir: Union[str, Path]) -> pd.DataFrame:
    """위험고지 캡처가 있는 영상 목록. 컬럼: 번호, path, gt_notice(CSV 정답 문구/심의번호) 외 원본 CSV 컬럼."""
    data_dir = Path(data_dir)
    frames = []
    for folder, gt_col in VIDEO_GT_COLUMN.items():
        d = data_dir / folder
        csvs = sorted(d.glob("*.csv"))
        if not csvs:
            continue
        df = _read_csv(csvs[0])
        df["dir"] = str(d)
        df["gt_notice"] = df[gt_col] if gt_col in df.columns else ""
        frames.append(df)
    if not frames:
        return pd.DataFrame(columns=["번호", "path", "gt_notice"])
    videos = pd.concat(frames, ignore_index=True)
    videos = videos[videos["캡처 파일"].notna()].copy()
    videos["path"] = [Path(d) / f for d, f in zip(videos["dir"], videos["캡처 파일"])]
    return videos[videos["path"].map(lambda p: p.exists())].reset_index(drop=True)


def load_ad_index(data_dir: Union[str, Path]) -> pd.DataFrame:
    """광고물 이미지 목록(ETF·보험·증권). 컬럼: 번호, path, 분류, 상품명 등."""
    d = Path(data_dir) / AD_DIR
    csv = d / AD_LIST_CSV
    if not csv.exists():
        return pd.DataFrame(columns=["번호", "path", "분류"])
    ads = _read_csv(csv)
    ads["path"] = ads["데이터셋 파일"].map(lambda s: d / s)
    return ads[ads["path"].map(lambda p: p.exists())].reset_index(drop=True)
