import pandas as pd
import re
import os
import json
import subprocess
import requests
import time
import yaml
import ipaddress
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from io import StringIO

# Rule sources can temporarily return 404 for an otherwise available file.
RETRYABLE_STATUS_CODES = {404, 429, 500, 502, 503, 504}
MAX_FETCH_ATTEMPTS = 5
MAX_RETRY_DELAY = 60

def get_retry_delay(response, attempt):
    retry_after = response.headers.get('Retry-After')
    try:
        delay = int(retry_after)
    except (TypeError, ValueError):
        try:
            retry_at = parsedate_to_datetime(retry_after)
            if retry_at.tzinfo is None:
                retry_at = retry_at.replace(tzinfo=timezone.utc)
            delay = (retry_at - datetime.now(timezone.utc)).total_seconds()
        except (TypeError, ValueError, OverflowError):
            delay = 5 * 2 ** attempt
    return min(max(delay, 0), MAX_RETRY_DELAY)

# 映射字典
MAP_DICT = {'DOMAIN-SUFFIX': 'domain_suffix', 'HOST-SUFFIX': 'domain_suffix', 'host-suffix': 'domain_suffix', 'DOMAIN': 'domain', 'HOST': 'domain', 'host': 'domain',
            'DOMAIN-KEYWORD':'domain_keyword', 'HOST-KEYWORD': 'domain_keyword', 'host-keyword': 'domain_keyword', 'IP-CIDR': 'ip_cidr',
            'ip-cidr': 'ip_cidr', 'IP-CIDR6': 'ip_cidr',
            'IP6-CIDR': 'ip_cidr','SRC-IP-CIDR': 'source_ip_cidr', 'DST-PORT': 'port',
            'SRC-PORT': 'source_port', "URL-REGEX": "domain_regex", "DOMAIN-REGEX": "domain_regex"}

def get_url(url):
    headers = {'User-Agent': 'Mozilla/5.0'}
    for attempt in range(MAX_FETCH_ATTEMPTS):
        try:
            response = requests.get(url, headers=headers, timeout=30)
        except requests.RequestException as error:
            print(f"Fetch attempt {attempt + 1}/{MAX_FETCH_ATTEMPTS} failed: {url}: {error}", flush=True)
            if attempt == MAX_FETCH_ATTEMPTS - 1:
                raise
            delay = min(5 * 2 ** attempt, MAX_RETRY_DELAY)
        else:
            if response.status_code >= 400:
                print(f"Fetch attempt {attempt + 1}/{MAX_FETCH_ATTEMPTS}: HTTP {response.status_code}: {url}; "
                      f"CF-Ray: {response.headers.get('CF-Ray', '-')}", flush=True)
            if response.status_code not in RETRYABLE_STATUS_CODES or attempt == MAX_FETCH_ATTEMPTS - 1:
                response.raise_for_status()
                return response
            delay = get_retry_delay(response, attempt)
        print(f"Retrying in {delay}s", flush=True)
        time.sleep(delay)

def read_yaml_from_url(url):
    response = get_url(url)
    yaml_data = yaml.safe_load(response.text)
    return yaml_data

def read_list_from_url(url):
    response = get_url(url)
    csv_data = StringIO(response.text)
    df = pd.read_csv(csv_data, header=None, names=['pattern', 'address', 'other', 'other2', 'other3'], on_bad_lines='skip')
    filtered_rows = []
    rules = []
    # 处理逻辑规则
    if 'AND' in df['pattern'].values:
        and_rows = df[df['pattern'].str.contains('AND', na=False)]
        for _, row in and_rows.iterrows():
            rule = {
                "type": "logical",
                "mode": "and",
                "rules": []
            }
            pattern = ",".join(row.values.astype(str))
            components = re.findall(r'\((.*?)\)', pattern)
            for component in components:
                for keyword in MAP_DICT.keys():
                    if keyword in component:
                        match = re.search(f'{keyword},(.*)', component)
                        if match:
                            value = match.group(1)
                            rule["rules"].append({
                                MAP_DICT[keyword]: value
                            })
            rules.append(rule)
    for index, row in df.iterrows():
        if 'AND' not in row['pattern']:
            filtered_rows.append(row)
    df_filtered = pd.DataFrame(filtered_rows, columns=['pattern', 'address', 'other', 'other2', 'other3'])
    return df_filtered, rules

def is_ipv4_or_ipv6(address):
    try:
        ipaddress.IPv4Network(address)
        return 'ipv4'
    except ValueError:
        try:
            ipaddress.IPv6Network(address)
            return 'ipv6'
        except ValueError:
            return None

def parse_and_convert_to_dataframe(link):
    rules = []
    # 根据链接扩展名分情况处理
    if link.endswith('.yaml') or link.endswith('.txt'):
        try:
            yaml_data = read_yaml_from_url(link)
            rows = []
            if not isinstance(yaml_data, str):
                items = yaml_data.get('payload', [])
            else:
                lines = yaml_data.splitlines()
                line_content = lines[0]
                items = line_content.split()
            for item in items:
                address = item.strip("'")
                if ',' not in item:
                    if is_ipv4_or_ipv6(item):
                        pattern = 'IP-CIDR'
                    else:
                        if address.startswith('+') or address.startswith('.'):
                            pattern = 'DOMAIN-SUFFIX'
                            address = address[1:]
                            if address.startswith('.'):
                                address = address[1:]
                        else:
                            pattern = 'DOMAIN'
                else:
                    pattern, address = item.split(',', 1)
                if ',' in address:
                    address = address.split(',', 1)[0]
                rows.append({'pattern': pattern.strip(), 'address': address.strip(), 'other': None})
            df = pd.DataFrame(rows, columns=['pattern', 'address', 'other'])
        except:
            df, rules = read_list_from_url(link)
    else:
        df, rules = read_list_from_url(link)
    return df, rules

# 对字典进行排序，含list of dict
def sort_dict(obj):
    if isinstance(obj, dict):
        return {k: sort_dict(obj[k]) for k in sorted(obj)}
    elif isinstance(obj, list) and all(isinstance(elem, dict) for elem in obj):
        return sorted([sort_dict(x) for x in obj], key=lambda d: sorted(d.keys())[0])
    elif isinstance(obj, list):
        return sorted(sort_dict(x) for x in obj)
    else:
        return obj

def parse_list_file(name, link, output_directory):
    df, _ = parse_and_convert_to_dataframe(link)
    df = df[~df['pattern'].str.contains('#')].reset_index(drop=True)  # 删除pattern中包含#号的行
    df = df[df['pattern'].isin(MAP_DICT.keys())].reset_index(drop=True)  # 删除不在字典中的pattern
    df = df.drop_duplicates().reset_index(drop=True)  # 删除重复行
    df['pattern'] = df['pattern'].replace(MAP_DICT)  # 替换pattern为字典中的值
    os.makedirs(output_directory, exist_ok=True)  # 创建自定义文件夹

    result_rules = {"version": 2, "rules": []}
    domain_entries = []
    for pattern, addresses in df.groupby('pattern')['address'].apply(list).to_dict().items():
        if pattern == 'domain_suffix':
            rule_entry = {pattern: [address.strip() for address in addresses]}
            result_rules["rules"].append(rule_entry)
        elif pattern == 'domain':
            domain_entries.extend([address.strip() for address in addresses])
        else:
            rule_entry = {pattern: [address.strip() for address in addresses]}
            result_rules["rules"].append(rule_entry)
    # 删除 'domain_entries' 中的重复值
    domain_entries = list(set(domain_entries))
    if domain_entries:
        result_rules["rules"].insert(0, {'domain': domain_entries})

    # 使用 output_directory 拼接完整路径
    file_name = os.path.join(output_directory, f"{name}.json")
    with open(file_name, 'w', encoding='utf-8') as output_file:
        result_rules_str = json.dumps(sort_dict(result_rules), ensure_ascii=False, indent=2)
        result_rules_str = result_rules_str.replace('\\\\', '\\')
        output_file.write(result_rules_str)

    srs_path = file_name.replace(".json", ".srs")
    subprocess.run(["sing-box", "rule-set", "compile", "--output", srs_path, file_name], check=True)
    return file_name

# 读取 links.txt 中的规则名称和链接并生成对应的 JSON 文件
with open("../links.txt", 'r') as links_file:
    links = links_file.read().splitlines()

links = [l for l in links if l.strip() and not l.strip().startswith("#")]

output_dir = "./"
result_file_names = []

for line in links:
    name, link = line.split()
    result_file_name = parse_list_file(name, link, output_directory=output_dir)
    result_file_names.append(result_file_name)

# 打印生成的文件名
# for file_name in result_file_names:
    # print(file_name)
