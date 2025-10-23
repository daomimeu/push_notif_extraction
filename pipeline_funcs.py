import pandas as pd
import numpy as np

import os
import shutil

from tenacity import retry, stop_after_attempt, wait_fixed
import json
import requests
import time


def process_smp_report (smp_report_path):
    df = pd.read_excel(smp_report_path)

    #identify and remove test and invalid campaigns 
    df['Test'] = np.where((df['Marketing Title'].str.lower().str.contains('|'.join(['test', 'dry']))) | (~df['Marketing Title'].str.contains(r'^\d{10}')), 1, 0)
    df = df[df['Test'] == 0]

    df['cid'] = df['Marketing Title'].str[:10].astype(str)
    df['market'] = df['Country'].str[:2]
    
    markets = ['AUS', 'IDN', 'MYS', 'NZL', 'PHL', 'SGP', 'THA', 'VNM']
    df['Market_Area'] = df['Country'].str[:2]
    df['Country'] = np.where(df['Country'].isin(markets), 1, 0)
    df = df[df['Country'] == 1]

    df = df[~((df.duplicated(subset='cid')) & ((df['Status'] == 'EXPIRED') | (df['Status'] == 'CANCELED')))]
    df = df[~(df.duplicated(subset='cid'))]

    asset_id_list = []
    phone_display_list = []
    phone_banner_list = []
    tablet_display_list = []
    tablet_banner_list = []
    ticker_list = []
    title_list = []
    text_list = []

    for json_data_str in df['Contents'].astype(str):
        parsed_data = json.loads(json_data_str)
        
        phone_display = parsed_data.get('phone', {}).get('en_US', {}).get('image', {}).get('display','').split('/')[-1]
        phone_banner = parsed_data.get('phone', {}).get('en_US', {}).get('image', {}).get('banner', '').split('/')[-1]
        tablet_display = parsed_data.get('tablet', {}).get('en_US', {}).get('image', {}).get('display', '').split('/')[-1]
        tablet_banner = parsed_data.get('tablet', {}).get('en_US', {}).get('image', {}).get('banner', '').split('/')[-1]

        ticker_phone = parsed_data.get('phone', {}).get('en_US', {}).get('ticker')
        ticker_tablet = parsed_data.get('tablet', {}).get('en_US', {}).get('ticker')
        title_phone = parsed_data.get('phone', {}).get('en_US', {}).get('title')
        title_tablet = parsed_data.get('tablet', {}).get('en_US', {}).get('title')
        text_phone = parsed_data.get('phone', {}).get('en_US', {}).get('text')
        text_tablet = parsed_data.get('tablet', {}).get('en_US', {}).get('text')

        asset_id = phone_display if phone_display != '' else tablet_display
        ticker = ticker_phone if ticker_phone != '' else ticker_tablet
        title = title_phone if title_phone != '' else title_tablet
        text = text_phone if text_phone != '' else text_tablet

        asset_id_list.append(asset_id)
        phone_display_list.append(phone_display)
        phone_banner_list.append(phone_banner)
        tablet_display_list.append(tablet_display)
        tablet_banner_list.append(tablet_banner)

        ticker_list.append(ticker)
        title_list.append(title)
        text_list.append(text)

    df['asset_id'] = asset_id_list
    df['phone_display'] = phone_display_list
    df['phone_banner'] = phone_banner_list
    df['tablet_display'] = tablet_display_list
    df['tablet_banner'] = tablet_banner_list
    df['ticker'] = ticker_list
    df['title'] = title_list
    df['text'] = text_list
    
    df = df[~((df.duplicated(subset='cid')) & (df['phone_display'] == ''))]

    df[['cid', 'asset_id','market', 'phone_display', 'phone_banner', 'tablet_display', 'tablet_banner', 'ticker','title','text']].to_excel(smp_report_path, index=False)

    return


def empty_folder(img_folder, text_folder):
    confirm = input("You are about to delete img_folder and text_folder. Proceed? (y/n)")
    if confirm == 'y':
        for path in [img_folder,text_folder]:
            shutil.rmtree(path)
            os.makedirs(path)
    
    return


def download_img (smp_report_path, img_folder_path):
    df = pd.read_excel(smp_report_path)

    base_url = 'https://cdn.pushmessage.samsung.com/api/contents/temporary/market/uploads/images/'

    def download_and_save_image(url, save_path):
        try:
            img_data = requests.get(url).content
            with open(save_path, 'wb') as handler:
                handler.write(img_data)
        except requests.exceptions.RequestException as e:
            print(f"Error downloading the image from {url}: {e}")

    for index, row in df.iterrows():
        cid_market = f"{row['cid']}_{row['market']}"
        columns = ['phone_display', 'phone_banner', 'tablet_display', 'tablet_banner']
        
        for column in columns:
            if pd.notna(row[column]):  # Check if the cell is not NaN
                image_url = base_url + row[column]
                save_path = os.path.join(img_folder_path, f"0000{cid_market}_{column}.jpg")
                download_and_save_image(image_url, save_path)
                time.sleep(0.5)

    return 


def extract_text(img_folder_path, text_folder_path, link_to_tesseract):
    import utils.img_text_extract as imtext
    import utils.img_processing as improc

    img_dict = improc.list_img(img_folder_path, open_img=True) #this will give a dict of {key = img file name : value = the opened image}

    for file_name, img in img_dict.items():
        market = file_name.split('.')[0].split('_')[-1]

        langs = {
        'VN': "vie+eng",
        'TH': "tha+eng"
        }
        default_lang = "eng"

        language = langs.get(market, default_lang)

        text = imtext.text_extract(img, lang=language, link_to_tesseract=link_to_tesseract)

        imtext.create_text_file(text, text_folder_path, image_name=file_name.split('.')[0])

    return


def qc_check_count_files(img_folder_path, text_folder_path):

    def count_files(folder_path, extension):
        file_list = [f for f in os.listdir(folder_path) if f.endswith(extension)]
        return len(file_list)

    count_original = count_files(folder_path = img_folder_path, extension = '.jpg')
    count_text = count_files(folder_path = text_folder_path, extension = '.txt')

    # Print counts
    print(f'Image files: {count_original}')
    print(f'Text files: {count_text}')

    # Check for equality
    if count_original == count_text:
        print("Perfect, no error!")
    else:
        print("Error, please double-check.")
    
    return


def qc_check_smp_report(smp_report_path, bo_report_path):
    df_smp = pd.read_excel(smp_report_path)
    df_bo = pd.read_excel(bo_report_path, skiprows = 5)

    smp_list = set(df_smp['cid'].astype(str).tolist())
    bo_list = set(df_bo['Campaign Id'].astype(str).tolist())

    errors = []
    for element in smp_list:
        if element not in bo_list:
            errors.append(element)
    
    if not errors:
        print('Perfect, no error!')
    else:
        print('Elements in smp_report but not in bo_report:')
        for error in errors:
            print(error)

    return 


def update_bq_table(smp_report_path, data_backup_path, service_account_json):
    from google.cloud import bigquery
    from google.oauth2 import service_account

    df = pd.read_excel(smp_report_path)
    df['HYBRIS_ID'] = '0000'+ df['cid'].astype(str)

    df_data_backup = df[['HYBRIS_ID', 'asset_id','phone_display', 'phone_banner', 'tablet_display','tablet_banner', 'ticker', 'title', 'text']].copy()
    df_data_backup.to_parquet(f'{data_backup_path}.parquet', index=False)

    # Upload campaign_asset in data-
    df_data_backup['channel'] = 'PUSH'
    df_upload_bq = df_data_backup[['HYBRIS_ID', 'channel', 'asset_id', 'phone_display', 'phone_banner', 'tablet_display','tablet_banner', 'ticker', 'title', 'text']]    

    credentials = service_account.Credentials.from_service_account_file(service_account_json)
    client = bigquery.Client(project = 'xxx', credentials=credentials)
    
    tbl_campaign_asset = client.dataset('gcdm').table('campaign_asset_push_temp')

    load_job = client.load_table_from_dataframe(df_upload_bq, tbl_campaign_asset)
    load_job.result()

    # Merge with existing campaign_asset table
    QUERY = (
        f"""

        MERGE `xxx.gcdm.campaign_asset_push` T
        USING `xxx.gcdm.campaign_asset_push_temp` S
        ON T.HYBRIS_ID = S.HYBRIS_ID
        WHEN NOT MATCHED THEN
        INSERT ROW
        ;

        DROP TABLE IF EXISTS `xxx.gcdm.campaign_asset_push_temp`
        ;

        """
    )

    query_job = client.query(QUERY)
    result = query_job.result()

    return


@retry(stop=stop_after_attempt(3), wait=wait_fixed(15))
def upload_to_bucket(bucket_name, blob_name, path_to_file, storage_client=None, service_account_json=None):
    from google.cloud import storage

    if service_account_json:
        storage_client = storage.Client.from_service_account_json(service_account_json)

    bucket = storage_client.get_bucket(bucket_name)
    blob = blob = bucket.blob(blob_name)
    blob.upload_from_filename(path_to_file)

    return