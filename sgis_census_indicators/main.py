import argparse
import os
import re
from pathlib import Path

import boto3
import requests
from botocore.exceptions import NoCredentialsError
from dotenv import load_dotenv
import jsonlines


def get_access_token(consumer_key: str, consumer_secret: str):
    """
    SGIS로부터 Access Token을 받는 함수

    :param consumer_key: API 신청 후 받은 "서비스 ID"
    :param consumer_secret: API 신청 후 받은 "보안 Key"
    :return: Access Token 값
    """

    response = requests.get(
        url="https://sgisapi.mods.go.kr/OpenAPI3/auth/authentication.json",
        params={
            "consumer_key": consumer_key,
            "consumer_secret": consumer_secret
        },
        timeout=30
    )
    response.raise_for_status()
    payload = response.json()
    if payload["errCd"] != 0:
        raise RuntimeError(f'SGIS 토큰 발급 실패 ({payload["errCd"]}): {payload["errMsg"]}')
    return payload["result"]["accessToken"]


def get_data_from_api(adm_cd: str | None, year: int):
    """
    API를 통해서 데이터를 수집하는 메서드
    * 변수 설정 (.env 파일로 "서비스 ID"와 "보안 Key" 이용)
    * "get_acess_token" 메서드를 통해 토큰 받기
    * API 요청
        * 파라미터로 "low_search" 값은 1로 고정
    * API 요청 결과에 따른 에러 처리
        * "errCd" 값이 0이 아닐 때 예외처리
        * "errMsg" 값이 "검색결과가 존재하지 않습니다" 일 때에는 None값 리턴
        * 그 외 에러의 경우 예외처리하여 종료되도록 구현

    :param adm_cd: 행정구역코드 (5자리 시군구, 2자리 시도, None이면 전국)
    :param year:  기준연도
    :return:  API 수집 결과 (List of Dictionary 형태로)
    """

    params = {"year": year, "low_search": 1}
    if adm_cd is not None:
        params["adm_cd"] = adm_cd

    for _ in range(2):
        params["accessToken"] = get_access_token(
            consumer_key=os.environ["SGIS_CONSUMER_KEY"],
            consumer_secret=os.environ["SGIS_CONSUMER_SECRET"],
        )
        response = requests.get(
            url="https://sgisapi.mods.go.kr/OpenAPI3/stats/population.json",
            params=params,
            timeout=30,
        )
        response.raise_for_status()
        payload = response.json()
        if payload["errCd"] != -401:
            break

    if payload["errCd"] == 0:
        return payload["result"]
    if payload["errMsg"].strip().rstrip(".") == "검색결과가 존재하지 않습니다":
        return None
    details = f"year={year}, adm_cd={adm_cd}, trId={payload.get('trId', '-')}"
    raise RuntimeError(
        f'SGIS 통계 조회 실패 ({payload["errCd"]}): {payload["errMsg"]} ({details})'
    )


def save_file(content, file_name, file_type):
    """
    수집한 데이터를 로컬에 파일로 저장하는 메서드
    * 데이터 저장 형태
        { 통계 정보 #1 }
        { 통계 정보 #2 }
        ...
        { 통계 정보 #n }
    * JSON 파일로 저장

    :param content: 저장하고자 하는 데이터
    :param file_name: 저장하고자 하는 로컬 파일명
    :param file_type: 저장하고자 하는 파일 형태 (json)
    """
    if file_type != "json":
        raise ValueError("S3에 업로드할 파일의 유형은 JSON이어야 합니다.")

    with jsonlines.open(file_name, "w") as file:
        file.write_all(content)


def upload_to_s3(file_name, bucket_name, object_name):
    """
    로컬 파일을 S3에 저장하는 함수
    * AWS 자격 증명이 없을 경우 에러 처리

    :param file_name: 로컬 파일명
    :param bucket_name: S3 버킷명
    :param object_name: S3 객체명
    """

    try:
        session = boto3.Session(
            profile_name=os.environ["AWS_PROFILE"],
            region_name=os.environ["S3_REGION"],
        )
        session.client("s3").upload_file(file_name, bucket_name, object_name)
    except NoCredentialsError as error:
        raise RuntimeError("AWS 자격 증명을 찾을 수 없습니다.") from error


def main():
    """
    메인 함수
    * API를 이용해 데이터를 수집하고 이를 S3에 저장하는 로직
        * Python 파일 실행 시 Argument 입력받기
        * Argument에 맞게 데이터 수집
        * 데이터 수집 후 S3 업로드
    * Python 파일 실행할 때 입력받은 Argument 처리
        "-i" : 데이터 수집 초기 여부, "y" 또는 "n" (그외는 에러 처리), 필수 값
        "-a" : 행정구역코드 (5자리), 옵션 값
        "-y" : 기준연도, 옵션값
    * Argument "-i" 값이 "y"일 경우 2015년부터 2023년까지 전국 데이터를 조회해 행정구역별로 저장
    * Argument "-i" 값이 "n"일 경우 입력받은 "-a", "-y" 값을 이용해서 데이터 수집 처리
    * 로컬 저장 경로는 sgis_census_indicators/results/total_statics/total_year=[연도]/total_adm_cd=[코드]/result.json
    * S3의 경로는 다음과 같이 진행
        * s3://[버킷명]/total_statistics/[파티션 키 설정]/result.json
        * 파티션 키는 "total_year" --> "total_adm_cd" 순서로 진행
    """

    parser = argparse.ArgumentParser(description="연구 통계 API")
    parser.add_argument(
        "-i", "--initialization",
        required=True,
        choices=("y", "n"),
        help="데이터 수집 초기 여부 (y/n)"
    )
    parser.add_argument(
        "-a", "--adm_cd",
        type=str,
        help="행정구역코드"
    )
    parser.add_argument(
        "-y", "--year",
        type=int,
        help="기준연도"
    )
    args = parser.parse_args()

    if args.adm_cd is not None and not re.fullmatch(r"[0-9]{5}", args.adm_cd):
        parser.error("-a는 숫자 5자리여야 합니다.")
    if args.initialization == "n" and (args.adm_cd is None or args.year is None):
        parser.error("-i n에는 -a와 -y가 모두 필요합니다.")

    load_dotenv()
    years = range(2015, 2024) if args.initialization == "y" else [args.year]
    bucket_name = os.environ["S3_BUCKET"]
    results_dir = Path(__file__).resolve().parent / "results" / "total_statics"
    for year in years:
        area_code = None if args.initialization == "y" else args.adm_cd
        print(f"year={year}, area_code={area_code}", flush=True)
        content = get_data_from_api(adm_cd=area_code, year=year)
        if not content:
            print(f"조회 결과가 없습니다. (year={year}, adm_cd={area_code})", flush=True)
            continue

        if area_code is None:
            content_by_area = {}
            for row in content:
                partition_code = row["adm_cd"].ljust(5, "0")
                content_by_area.setdefault(partition_code, []).append(row)
        else:
            content_by_area = {area_code: content}

        for area_code, rows in content_by_area.items():
            partition_path = f"total_year={year}/total_adm_cd={area_code}/result.json"
            local_path = results_dir / partition_path
            local_path.parent.mkdir(parents=True, exist_ok=True)
            file_name = str(local_path)
            object_name = f"total_statistics/{partition_path}"
            save_file(rows, file_name, "json")
            upload_to_s3(file_name, bucket_name, object_name)


if __name__ == "__main__":
    main()