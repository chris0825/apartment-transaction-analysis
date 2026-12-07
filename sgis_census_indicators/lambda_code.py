import json
import re
from contextlib import closing
from urllib.parse import unquote_plus

import boto3


S3 = boto3.client("s3")
SOURCE_KEY = re.compile(
    r"total_statistics/(?P<partition>total_year=(?P<year>[0-9]{4})/"
    r"total_adm_cd=[^/]+/result\.json)"
)
DISTRICT_NAMES = {
    "11010": "종로구",
    "11020": "중구",
    "11030": "용산구",
    "11040": "성동구",
    "11050": "광진구",
    "11060": "동대문구",
    "11070": "중랑구",
    "11080": "성북구",
    "11090": "강북구",
    "11100": "도봉구",
    "11110": "노원구",
    "11120": "은평구",
    "11130": "서대문구",
    "11140": "마포구",
    "11150": "양천구",
    "11160": "강서구",
    "11170": "구로구",
    "11180": "금천구",
    "11190": "영등포구",
    "11200": "동작구",
    "11210": "관악구",
    "11220": "서초구",
    "11230": "강남구",
    "11240": "송파구",
    "11250": "강동구"
}
COLUMN_TYPES = {
    "adm_cd": str,
    "adm_nm": str,
    "tot_ppltn": int,
    "avg_age": float,
    "ppltn_dnsty": float,
    "aged_child_idx": float,
    "oldage_suprt_per": float,
    "juv_suprt_per": float,
    "tot_family": int,
    "avg_fmember_cnt": float,
    "tot_house": int,
    "nongga_cnt": int,
    "nongga_ppltn": int,
    "imga_cnt": int,
    "imga_ppltn": int,
    "naesuoga_cnt": int,
    "naesuoga_ppltn": int,
    "haesuoga_cnt": int,
    "haesuoga_ppltn": int,
    "employee_cnt": int,
    "corp_cnt": int
}


def transform_row(row, year):
    result = {column: None if value == "N/A" else value for column, value in row.items()}
    for column, convert in COLUMN_TYPES.items():
        value = result.get(column)
        result[column] = None if value is None else convert(value)

    adm_cd = result["adm_cd"]
    upper_adm_cd = adm_cd[:5] if adm_cd is not None else None
    result["year"] = year
    result["upper_adm_cd"] = upper_adm_cd
    result["upper_adm_nm"] = DISTRICT_NAMES.get(upper_adm_cd)
    return result


def lambda_handler(event, context):
    for record in event["Records"]:
        bucket = record["s3"]["bucket"]["name"]
        source_key = unquote_plus(record["s3"]["object"]["key"])
        match = SOURCE_KEY.fullmatch(source_key)
        if match is None:
            continue

        year = int(match["year"])
        destination_key = f"total_statistics_processed/{match['partition']}"
        response = S3.get_object(Bucket=bucket, Key=source_key)
        with closing(response["Body"]) as body:
            # main.py writes one JSON object per line, despite the .json suffix.
            output = "".join(
                json.dumps(
                    transform_row(json.loads(line), year),
                    ensure_ascii=False,
                    allow_nan=False,
                ) + "\n"
                for line in body.iter_lines()
                if line.strip()
            )

        S3.put_object(
            Bucket=bucket,
            Key=destination_key,
            Body=output.encode("utf-8"),
            ContentType="application/x-ndjson",
        )