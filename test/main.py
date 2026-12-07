def processing_data(root):
    list_temp = list()

    # [{거래 #1}, {거래 #2}]
    for item in root.iter("item"):
        dict_item = {
            "sggCd": item.find("sggCd").text,
            "umdNm": item.find("umdNm").text,
            "aptNm": item.find("aptNm").text,
            "jibun": item.find("jibun").text,
            "excluUseAr": item.find("excluUseAr").text,
            "dealYear": item.find("dealYear").text,
            "dealMonth": item.find("dealMonth").text,
            "dealDay": item.find("dealDay").text,
            "dealAmount": item.find("dealAmount").text,
            "floor": item.find("floor").text,
            "buildYear": item.find("buildYear").text,
            "cdealType": item.find("cdealType").text,
            "cdealDay": item.find("cdealDay").text,
            "dealingGbn": item.find("dealingGbn").text,
            "estateAgentSggNm": item.find("estateAgentSggNm").text,
            "rgstDate": item.find("rgstDate").text,
            "aptDong": item.find("aptDong").text,
            "slerGbn": item.find("slerGbn").text,
            "buyerGbn": item.find("buyerGbn").text,
            "landLeaseholdGbn": item.find("landLeaseholdGbn").text
        }
        list_temp.append(dict_item)

    return list_temp


def get_apt_trade_from_api(service_key: str, lawd_cd: str, deal_ymd: str):
    import requests
    import xml.etree.ElementTree as ET

    num_of_rows = 50
    page_no = 1
    list_result = list()

    end_point_url = ("https://apis.data.go.kr/1613000/RTMSDataSvcAptTrade/getRTMSDataSvcAptTrade?"
                     f"serviceKey={service_key}&LAWD_CD={lawd_cd}&DEAL_YMD={deal_ymd}"
                     f"&numOfRows={num_of_rows}&pageNo={page_no}")

    response = requests.get(end_point_url)
    print(response)
    print(response.text)
    root = ET.fromstring(response.text)

    # 2. 데이터 가공하기
    list_result = processing_data(root)

    return list_result


def save_file(content, file_name, file_type):
    import jsonlines
    # [{거래 #1}, {거래 #2}]
    # {거래 #1}
    # {거래 #2}
    if file_type == "json":
        with jsonlines.open(file_name, "w") as f:
            f.write_all(content)


def upload_to_s3(file_name, bucket_name, object_name):
    from botocore.exceptions import NoCredentialsError
    import boto3
    import os

    session = boto3.Session(
        profile_name=os.getenv("AWS_PROFILE"),
        region_name=os.getenv("S3_REGION")
    )
    s3_client = session.client("s3")

    try:
        s3_client.upload_file(file_name, bucket_name, object_name)
    except NoCredentialsError:
        print("AWS 자격 증명을 찾을 수 없습니다.")


def main():
    from dotenv import load_dotenv
    import os

    # 변수 설정
    load_dotenv()

    service_key = os.getenv("SERVICE_KEY")
    lawd_cd = "11110"   # 종로구
    deal_ymd = "202502"

    file_name = f"{deal_ymd}_{lawd_cd}_result.json"
    file_type = "json"

    service_key = os.getenv("SERVICE_KEY")
    bucket_name = os.getenv("S3_BUCKET")
    object_name = f"apt-trade-raw/deal_ymd={deal_ymd}/lawd_cd={lawd_cd}/result.json"

    # 1. API를 통해서 데이터 가져오기
    trade_result = get_apt_trade_from_api(service_key, lawd_cd, deal_ymd)

    # 3. 데이터를 파일로 저장하기
    save_file(trade_result, file_name, file_type)

    # 4. S3에 업로드하기
    upload_to_s3(file_name, bucket_name, object_name)

if __name__ == "__main__":
    main()