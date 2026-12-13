import json
import re
import uuid
from collections import Counter
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import pandas as pd
import plotly.express as px
import streamlit as st
from selenium import webdriver
from selenium.common.exceptions import NoSuchElementException, TimeoutException, WebDriverException
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.chrome.service import Service

st.set_page_config(page_title="내 경험과 채용 공고 매칭하기", layout="wide")

st.title("💼 나의 포트폴리오와 딱 맞는 채용 공고는?")
st.divider()

#직군
JOB_OPTIONS = [
    "영상·콘텐츠", "마케팅", "투자", "컨설팅", "행정", "공연·이벤트","경영기획",
    "방송", "언론", "디자인", "영업", "인사", "개발·데이터", "교육·연구","기타",
]

#역량
SKILL_OPTIONS = [
    "영상 제작", "영상 편집", "콘텐츠 기획", "자료 조사", "시장 조사",
    "마케팅", "SNS 운영", "투자 분석", "기업 분석", "엑셀",
    "문서 작성", "행사 운영", "디자인",
    "데이터 분석", "Python", "영어",
]
ACTIVITY_TYPES = ["인턴", "대외활동", "봉사활동", "동아리", "학회", "해외경험", "기타"]

if "activities" not in st.session_state:
    st.session_state.activities = []
if "interests" not in st.session_state:
    st.session_state.interests = []
if "custom_roles" not in st.session_state:
    st.session_state.custom_roles = []
if "custom_skills" not in st.session_state:
    st.session_state.custom_skills = []
if "postings" not in st.session_state:
    st.session_state.postings = []
if "search_note" not in st.session_state:
    st.session_state.search_note = ""
if "favorites" not in st.session_state:
    st.session_state.favorites = []
if "activity_form_version" not in st.session_state:
    st.session_state.activity_form_version = 0

#새로운 태그 만들기
def split_tags(value):
    return list(dict.fromkeys(x.strip() for x in re.split(r"[,\n]", value or "") if x.strip()))

#내가 추가한 직군 포함해서 모든 직군을 저장함
def all_roles():
    return list(dict.fromkeys(JOB_OPTIONS + st.session_state.custom_roles))

#추가한 역량 포함해서 모든 역량을 저장함
def all_skills():
    return list(dict.fromkeys(SKILL_OPTIONS + st.session_state.custom_skills))

#뛰어쓰기 등 지워줘서 비교 가능하게끔 만들어줌
def normalize_match_text(value):
    return re.sub(r"[^A-Za-z0-9가-힣]+", "", (value or "").lower())

def find_terms_in_categories(categories, choices):
    normalized_categories = [normalize_match_text(category) for category in categories]
    normalized_categories = [category for category in normalized_categories if category]
    category_matches = []

    for term in dict.fromkeys(choices):
        normalized_term = normalize_match_text(term)
        if normalized_term and any(
            normalized_term in category or category in normalized_term
            for category in normalized_categories
        ):
            category_matches.append(term)

    return category_matches




LINKAREER_URL = (
    "https://linkareer.com/list/recruit?filterBy_activityTypeID=5"
    "&filterBy_status=OPEN&orderBy_direction=DESC&orderBy_field=RECENT&page=1"
)

#공고 페이지 번호 바꿔주는 함수
def page_url(page_number):
    parts = urlsplit(LINKAREER_URL)
    query = dict(parse_qsl(parts.query))
    query["page"] = str(page_number)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), ""))


def make_driver():
    options = webdriver.ChromeOptions()
    options.binary_location = "/usr/bin/chromium"
    options.add_argument("--headless=new")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--disable-gpu")
    options.add_argument("--window-size=1440,1200")

    service = Service("/usr/bin/chromedriver")
    return webdriver.Chrome(service=service, options=options)

#HTML 
LISTING_BLOCK = 'tr:has(a.recruit-link[href*="/activity/"])'
COMPANY_NAME = '.company-name'
DEADLINE = '.item-recruit-close'
TITLE_LINK = 'a[href*="/activity/"]'
CATEGORY_TAGS = '.recruit-category'

#크롤링 함수
def crawl_linkareer(max_pages=10):
    driver = make_driver()
    collected = []
    seen = set()
    pages_searched = 0
    try:
        for page_number in range(1, max_pages + 1):
            driver.get(page_url(page_number))
            try:
                WebDriverWait(driver, 15).until(
                    EC.presence_of_element_located((By.CSS_SELECTOR, TITLE_LINK))
                )
            except TimeoutException:
                if page_number == 1:
                    raise RuntimeError("시간초과: 링커리어를 시간 내에 열리지 못했습니다")
                break

	
            pages_searched = page_number
            job_listings = driver.find_elements(By.CSS_SELECTOR, LISTING_BLOCK)
            if not job_listings and page_number == 1:
                raise RuntimeError(
                    "나에게 맞는 공고를 찾지 못하였습니다 :("
                )

            for job in job_listings:
                try:
                    title_link = job.find_element(By.CSS_SELECTOR, TITLE_LINK)
                    title = " ".join(title_link.text.split())
                    company = " ".join(job.find_element(By.CSS_SELECTOR, COMPANY_NAME).text.split())
                    deadline = " ".join(job.find_element(By.CSS_SELECTOR, DEADLINE).text.split())
                    href = (title_link.get_attribute("href") or "").strip()
                    category_elements = job.find_elements(By.CSS_SELECTOR, CATEGORY_TAGS)
                    categories = []
                    for element in category_elements:
                        categories.extend(
                            label.strip() for label in element.text.split("/") if label.strip())
                    categories = list(dict.fromkeys(categories))
                
                except NoSuchElementException:
                    continue

                if not company or not title or not href or href in seen:
                    continue

                seen.add(href)
                collected.append({
                    "company": company,
                    "title": title,
                    "categories": categories,
                    "deadline": deadline,
                    "url": href,
                })

        return collected, pages_searched
    finally:
        driver.quit()


def find_match(posting, activities, interests=()):
    categories = posting.get("categories", [])

    activity_matches = []
    matched_skills = []

    for activity in activities:

        role = activity.get("role", "")
        skills = activity.get("skills", [])
        activity_tags = []

        if role:
            activity_tags.append(role)
        activity_tags.extend(skills)
        matched_tags = find_terms_in_categories(categories, activity_tags)

        if matched_tags:
            activity_matches.append({
                "name": activity.get("name", "활동 기록"),
                "tags": matched_tags,
            })

        matched_skills.extend(tag for tag in matched_tags if tag in skills)

    matched_skills = list(dict.fromkeys(matched_skills))
    matched_interests = find_terms_in_categories(categories, interests)

    return {
        "matched": matched_skills,
        "interests": matched_interests,
        "related": activity_matches,
    }

def rank_postings(postings, activities):
    indexed = []
    for original_position, posting in enumerate(postings):
        match = find_match(posting, activities)
        if not match["related"]:
            continue
        related_activity_count = len(match["related"])
        indexed.append((original_position, posting, related_activity_count))


    indexed.sort(key=lambda item: (-item[2], item[0]))
    return [posting for _, posting, _ in indexed]


def render_posting(posting, interests):
    match = find_match(posting, st.session_state.activities, interests)
    with st.container(border=True):
        st.subheader(posting.get("title", "정보 없음"))

        favorite_url = posting.get("url", "")
        is_favorite = any(item.get("url") == favorite_url for item in st.session_state.favorites)
        if st.button("찜 취소" if is_favorite else "찜",type="primary" if is_favorite else "secondary",key=f"favorite_{favorite_url}",):
            if is_favorite:
                st.session_state.favorites = [
                    item for item in st.session_state.favorites
                  if item.get("url") != favorite_url]
            else:
                st.session_state.favorites.append({
                    "name": posting.get("title", "정보 없음"),
                    "url": favorite_url,
                    "deadline": posting.get("deadline", "정보 없음"),
                })
            st.rerun()

        st.write(f"기업명: {posting.get('company', '정보 없음')}")
        st.write(f"마감일: {posting.get('deadline', '정보 없음')}")
        if posting.get("url", "").startswith("http"):
            st.markdown(f"[공고 링크 열기]({posting['url']})")

        left, right = st.columns(2)
        with left:
            st.markdown(f"**관련 활동: {len(match['related'])}개**")
            if match["related"]:
                for activity in match["related"]:
                    st.write(f"- {activity['name']}: {', '.join(activity['tags'])}")

        with right:
            st.markdown("**내 경험과 겹치는 역량**")
            st.write(", ".join(match["matched"]) if match["matched"] else "겹치는 경험 역량을 찾지 못했어요.")
            st.markdown("**겹치는 관심사**")
            st.write(", ".join(match["interests"]) if match["interests"] else "겹치는 관심사가 없습니다")


with st.sidebar:
    st.header("메뉴")
    page = st.radio(
        "페이지 선택",
        ["프로그램 설명", "대시보드", "활동 기록하기", "공고 찾기"],
        label_visibility="collapsed",
        key="main_page",
    )

    st.divider()
    st.subheader("기록 백업")
    backup = json.dumps({
        "activities": st.session_state.activities,
        "interests": st.session_state.interests,
        "custom_roles": st.session_state.custom_roles,
        "custom_skills": st.session_state.custom_skills,
        "favorites": st.session_state.favorites,
    }, ensure_ascii=False, indent=2)
    st.download_button(
        "활동 기록 다운로드 (JSON)",
        backup,
        "활동기록_백업.json",
        "application/json",
        use_container_width=True,
    )
    uploaded = st.file_uploader("기록 불러오기", type=["json"], key="backup_upload")
    if uploaded and st.button("데이터 복원", use_container_width=True):
        try:
            data = json.load(uploaded)
            st.session_state.activities = data.get("activities", [])
            st.session_state.interests = data.get("interests", [])
            st.session_state.custom_roles = data.get("custom_roles", [])
            st.session_state.custom_skills = data.get("custom_skills", [])
            st.session_state.favorites = data.get("favorites", [])
            st.success("백업을 불러왔어요.")
            st.rerun()
        except (json.JSONDecodeError, AttributeError, TypeError):
            st.error("JSON 파일을 업로드해주세요.")
    st.caption("기록된 정보는 현재 브라우저 세션에서만 유지됩니다. 페이지를 닫기 전에 JSON 백업 파일을 다운로드해 보관해주세요. 이후 페이지 재접속 시 백업 파일을 업로드하면 기록을 불러올 수 있습니다.")

if page == "프로그램 설명":
    st.header("프로그램 설명")
    st.divider()
    st.markdown("""
    #### 프로그램 목적
    본 프로그램은 사용자가 직접 활동 경험을 기록하고 그걸 바탕으로 Linkareer에 있는 관련된 채용 공고를 찾아주는 웹앱입니다.

    #### 주요 기능
    ##### 1. "활동 기록하기" 페이지

    1-1. **활동 기록 추가하기**

    - 경험 정보를 입력할 수 있습니다. 각 기록마다 활동 이름, 활동 종류, 대표 직군, 활동 설명, 관련 역량에 대한 정보를 입력할 수 있고 관련 역량이 보기에 없는 경우에는 기타에 역량 키워드를 직접 추가할 수 있습니다.
    - 활동 이름, 종류, 대표 직군, 관련 역량은 필수 입력 사항입니다. 모든 필수 입력 항목이 입력되지 않은 경우 '활동 저장' 버튼을 누르면 오류 메시지가 나타나고 기록이 저장되지 않습니다.
    - 모든 필수 항목이 입력되면 활동이 저장되고 기록 추가 폼이 초기화되어 새로운 활동을 기록할 수 있습니다. '활동 설명'은 선택 입력 사항입니다.
    - 활동이 정상적으로 추가되면 '활동 기록이 저장됐습니다' 메시지가 페이지 상단에 나타납니다.
       
    1-2. **활동 기록 수정**
    - 활동 기록을 1개 이상 추가하면 기록 기능 밑에 수정 기능이 화면에 나타납니다. 수정할 활동을 drop-down 메뉴에서 선택하면 기록과 관련 정보를 불러올 수 있습니다.
    - 모든 정보를 수정할 수 있지만 필수 항목이 입력되지 않은 경우 '수정하기' 버튼을 누르면 오류 메시지가 나타나고 기록이 수정되지 않습니다.
    - 모든 필수 항목이 입력된 경우 '수정하기' 버튼을 누르면 페이지 상단에 '활동 기록이 수정되었습니다.' 메시지가 나타나고 기록이 수정됩니다.

    1-3. **활동 기록 삭제**
    - 활동 기록 수정·삭제에서 '수정할 활동'을 선택하면 기록이 불러와지고 '수정하기' 버튼 옆에 '활동 삭제' 버튼이 있습니다.
    - '활동 삭제' 버튼을 누르면 기록을 정말 삭제할 것인지 확인 메시지가 표시됩니다. '삭제하기'를 누르면 기록이 삭제되고 '취소'를 누르면 삭제되지 않습니다.
   
    ##### 2. "공고 찾기" 페이지

    2-1. **관심 직군 선택**
    - 관심 직군을 보기에서 선택하거나 직접 적어 추가할 수 있습니다. 관심 직군은 공고 검색 및 매칭 기준에 포함되지 않지만 매칭된 공고가 관심 직군과 겹치는지 별도로 표시하기 위해 추가됐습니다.
    - 관심 직군 표시는 필수 사항이 아니기 때문에 없으면 표시하지 않아도 됩니다.
      
    2-2. **경험과 관련된 공고 찾기**
    - 프로그램의 핵심 기능입니다.
    - 사용자가 기록한 활동들의 대표 직군과 관련 역량을 기준으로 링커리어의 채용 페이지에서 채용 공고를 크롤링합니다.
    - 링커리어 채용 페이지의 첫 10페이지를 대상으로 정보를 크롤링하며 공고 제목 밑에 적혀 있는 직군과 역량 정보를 사용자가 경험한 직군/역량과 비교하여 1개라도 겹치는 것이 있다면 공고를 수집하고 보여줍니다.
    - 첫 10페이지에서 겹치는 모든 공고를 수집하여 보여주며, 공고가 없는 경우에는 '활동 직군 또는 역량과 관련된 공고를 찾지 못했습니다'라는 안내 메시지가 표시됩니다.
    - 각 공고마다 공고명, 기업명, 마감일, 공고 링크, 공고와 관련된 활동 개수와 목록, 공고와 겹치는 사용자 역량, 공고와 겹치는 관심사가 표시됩니다. Selenium을 사용하여 크롤링합니다.

    2-3. **관심 있는 공고 찜하기·찜 취소**
    - 화면에 보여진 공고 중 관심 있는 공고는 '찜' 버튼을 눌러 따로 기록할 수 있습니다.
    - "찜' 버튼을 누르면 버튼이 "찜 취소" 버튼으로 바뀌고 "찜 취소' 버튼을 누르면 찜했던 공고가 취소되고 찜 기록에서 제외됩니다.
      
    ##### 3. '대시보드' 페이지

    3-1. **기록된 활동 시각화**
    - 사용자가 기록한 활동은 총 4개의 방식으로 시각화되고 이를 '대시보드' 페이지에서 볼 수 있습니다:
    - 1) 총 기록된 활동 수
    - 2) 모든 활동 기록이 저장된 표: 활동 이름, 활동 종류, 대표 직군, 관련 역량, 활동 설명을 확인할 수 있습니다
    - 3) 직군별 활동 비율: 각 직군이 활동 전체에서 차지하는 비율이 얼마인지 파이 차트로 확인할 수 있습니다
    - 4) 역량별 활동 개수: 전체 활동 기록을 바탕으로 각 역량 별 활동 개수를 바 그래프로 확인할 수 있습니다

    3-2. **관심 직군 개수 표시**
    - 사용자가 '공고 찾기' 페이지에서 선택한 '관심 직군'의 개수와 목록을 보여줍니다. 선택한 관심 직군이 없다면 없다고 표시됩니다.
      
    3-3 **찜한 공고 목록 표시 및 삭제**
    - '공고 찾기' 페이지에서 사용자가 찜한 공고를 표 형태로 보여줍니다. 찜한 공고의 공고명, 공고 링크, 마감일을 보여주고 공고 링크를 누르면 해당 공고의 링커리어 페이지로 바로 갈 수 있습니다.
    - 각 공고 옆에 '삭제' 버튼이 있는데 이를 누르면 해당 공고가 '찜' 목록에서 삭제됩니다.
      
    ##### 4. 활동 기록 및 찜 목록 백업
    4-1. **사용자 기록 다운로드**
    - 사용자가 입력한 활동 기록, 관심 직군, 찜한 공고를 하나의 JSON 파일로 다운로드 하여 기록을 저장할 수 있습니다. 이 파일은 새 브라우저 세션에서 프로그램을 사용할 때 이전 기록을 불러오기 위해 필요합니다.
   
    ##### 5. 이전 서비스 사용 기록 복원
    5-1. **이전 해당 서비스 사용 기록/데이터 복원**
    - 사용자가 이전에 해당 서비스를 사용하고 백업 JSON 파일을 다운로드 했다면, 그 파일을 다시 업로드해서 이전에 추가한 활동 기록, 관심 직군, 찜한 공고 데이터를 불러올 수 있습니다.
    - 이 기능을 통해 새 브라우저 세션에서도 이전 활동 기록과 프로그램 사용 내역을 불러올 수 있고 이어서 사용할 수 있습니다.
    
    """)

    st.markdown("""
    #### 사용 방법
    
    ##### '활동기록_백업.json' 파일을 불러와서 사용하기
    1. 사이드 메뉴의 '기록 불러오기'에 '활동기록_백업.json' 파일을 업로드하고 '데이터 복원' 버튼을 누릅니다
    2. '대시보드'에 json 파일에 있던 기록이 불러와지고 정보가 시각화됐는지 확인합니다.
    3. "찜한 공고" 테이블에 있는 공고 중 1개의 '공고 링크'를 눌러 해당 공고의 페이지가 잘 열리는지 확인합니다.
    4. "찜한 공고" 테이블에 있는 공고 중 1개를 '삭제' 버튼을 눌러 삭제합니다. '삭제' 버튼을 테이블에 해당 공고가 없어져야 합니다.
    5. 사이드 메뉴에서 **활동 기록하기** 페이지를 선택합니다
    6. **활동 기록을 추가합니다: ** 활동 이름, 활동 종류, 대표 직군, 관련 역량 (1개 이상) 정보를 입력하고 '활동 저장' 버튼을 눌러 활동을 기록합니다.
    - **활동 설명**은 선택 사항입니다. 필수 항목을 선택/입력하지 않으면 오류 메시지가 나오고 활동이 기록되지 않습니다.
    7. '활동 기록 수정·삭제'에서 '수정할 활동'을 1개 선택하여 수정 기능이 나타나는지 확인합니다.
    8. **활동을 수정합니다:** 활동 정보 중 아무거나 수정하고 '수정하기' 버튼을 누릅니다. 필수 항목이 비어 있다면 오류 메시지가 나타나고 기록이 수정되지 않습니다.
    - 필수 항목을 모두 채우고 '수정하기' 버튼을 누른다면 활동 기록이 수정되고 수정됐다는 메시지가 표시됩니다. 수정 사항은 '대시보드' 페이지의 '활동기록' 표에서 확인합니다.
    9. **활동 기록 수정.삭제'에서 활동을 삭제합니다:** '수정할 활동'에서 활동을 골라 '활동 삭제' 버튼을 누릅니다. 이후 확인 메시지에서 '삭제하기'를 누르면 활동이 삭제되고 '취소'를 누르면 활동 삭제가 취소됩니다.
    '삭제하기'를 눌러 활동을 취소해 봅니다. '대시보드'의 '활동 기록' 표에서 활동이 잘 삭제됐는지 확인합니다.
    10. 사이드 메뉴에서 '공고 찾기' 페이지로 넘어가 경험과 공고 매칭 기능을 사용해 봅니다.
    11. '관심 직군'에 내가 관심 있는 직군을 선택하거나 보기에 없으면 새로 입력합니다. 관심 직군이 없는 경우 직군을 선택하거나 추가하지 않아도 됩니다.
    12. '내 정보로 공고 찾기' 버튼을 눌러 내 경험에 있는 직군과 역량을 바탕으로 한 공고를 매칭해 봅니다. 크롤링이 끝나 관련된 공고가 화면에 표시되면 공고가 경험과 관련 있는지 확인합니다.
    - 관련 활동 개수와 내 경험과 겹치는 역량이 제대로 나오는지 확인하면 됩니다.
    13. '겹치는 관심사'에는 '겹치는 관심사가 없습니다' 혹은 위에서 고른 관심 직군이 알맞게 표시되는지 확인합니다.
    14. 화면에 표시된 공고 하나의 '공고 링크 열기'를 눌러 공고 링크로 연결되는지 확인합니다.
    15. 표시된 공고 중 1개의 '찜' 버튼을 눌러 공고를 '찜'합니다. '대시보드' 페이지의 '찜한 공고' 표에 해당 공고가 추가됐는지 확인합니다.
    16. '공고 찾기' 페이지로 돌아와 방금 '찜'한 공고의 '찜 취소' 버튼을 눌러 취소합니다. '대시보드' 페이지의 '찜한 공고' 표에 해당 공고가 없어졌는지 확인합니다.
    17. 사이드 메뉴에 있는 '활동 기록 다운로드' 버튼을 눌러 지금까지의 나의 활동 기록과 '찜'기록을 json 파일로 다운로드 합니다. 버튼을 누르면 자동으로 다운로드 됩니다.

       """)
    st.markdown("""
    #### 실행 결과
    - 웹앱을 실행하면 사이드 메뉴에 '프로그램 설명,' '대시보드,' '활동 기록하기,' '공고 찾기,' 페이지들과 json 파일 다운로드 버튼, 업로드 버튼이 있습니다.
    - 테스트 '활동기록_백업.json' 파일을 업로드하면 '대시보드'가 업데이트되며 기능 3-1의 모든 활동 시각화가 정상적으로 업데이트되고 보입니다. 기능 3-3의
    '찜' 표도 업데이트되어 찜한 공고로 추가됐습니다.
    - '활동 기록하기' 페이지는 활동 기록하고 수정하는 기능들이 표시됐습니다. 입력/업로드된 데이터가 없다면 '수정하기/삭제하기' 기능은 아직 보이지 않을 것이고 활동 기록이 1개라도 존재하면 '수정하기/삭제하기' 기능이 화면에 보일 것입니다.
    - '공고 찾기' 페이지에는 관심 직군을 추가하는 기능과 '내 정보로 공고 찾기' 버튼이 보입니다. 활동 기록이 1개 이상 존재하면 '내 정보로 공고 찾기' 버튼이 활성화될 것이고 이를 누르면 나의 경험을 기반으로 관련된 공고 목록이 나올 것입니다. 표시되는 공고는 관련된 경험이 적어도 1개 있어야 하고 관련된 경험이 없는 공고는 표시되면 안됩니다.
    - 각 공고에는 공고명, 기업명, 마감일, 원문 링크와 관련 활동 및 겹치는 역량이 적혀 있습니다. 공고와 관심 직군도 겹치면 해당 관심사가 별도로 표시됩니다.
    
    
    - 웹앱이 정상적으로 실행됐다면 '사용 방법'의 모든 기능이 가능할 것입니다.
    
   """)



if page == "대시보드":
    st.header("한눈에 보기")
    activities = st.session_state.activities
    metric1, metric2 = st.columns(2)
    metric1.metric("기록된 활동", len(activities))

    with metric2:
        st.metric("관심 직군", len(st.session_state.interests))
        if st.session_state.interests:
            st.caption("관심 직군: " + ", ".join(st.session_state.interests))
        else:
            st.caption("선택한 관심 직군이 없습니다")


    if not activities:
        st.info("‘활동 기록하기’ 페이지에서 나의 경험을 추가하세요")
    else:
        df = pd.DataFrame(activities)
        st.subheader("활동 기록")
        display_df = df[["name", "activity_type", "role", "skills", "description"]].rename(columns={
            "name": "활동 이름", "activity_type": "활동 종류", "role": "대표 직군", "skills": "관련 역량", "description": "활동 설명"
        })
        st.dataframe(display_df, use_container_width=True, hide_index=True)
        left, right = st.columns(2)
        with left:
            role_counts = Counter(a.get("role", "미분류") or "미분류" for a in activities)
            role_df = pd.DataFrame(role_counts.items(), columns=["직군", "활동 수"])
            st.plotly_chart(px.pie(role_df, names="직군", values="활동 수", title="직군별 활동 비율"), use_container_width=True)
        with right:
            skill_counts = Counter(skill for a in activities for skill in a.get("skills", []))
            if skill_counts:
                skill_df = pd.DataFrame(
                    skill_counts.items(),
                    columns=["역량", "활동 수"],
                ).sort_values("활동 수", ascending=True)
                skill_df["표시 개수"] = skill_df["활동 수"].clip(upper=5)
                skill_chart = px.bar(	
                    skill_df,
                    x="표시 개수",
                    y="역량",
                    orientation="h",
                    title="역량별 활동 개수",
                    custom_data=["활동 수"],
                    labels={"표시 개수": "활동 수"},)
                skill_chart.update_traces(
                    hovertemplate="%{y}<br>활동 수: %{customdata[0]}<extra></extra>")
                skill_chart.update_xaxes(
                    tickmode="array",
                    tickvals=[0, 1, 2, 3, 4, 5],
                    ticktext=["0", "1", "2", "3", "4", "5+"],
                    range=[0, 5.5],)
                st.plotly_chart(skill_chart, use_container_width=True)

            else:
                st.info("활동에 관련 역량을 입력하면 막대그래프가 표시돼요.")

    st.divider()
    st.subheader(f"찜한 공고 ({len(st.session_state.favorites)}개)")
    if st.session_state.favorites:
        favorite_headers = st.columns([3, 5, 2, 1])
        favorite_headers[0].markdown("**공고명**")
        favorite_headers[1].markdown("**공고 링크**")
        favorite_headers[2].markdown("**마감일**")
        favorite_headers[3].markdown("****")

        for favorite in st.session_state.favorites:
            favorite_row = st.columns([3, 5, 2, 1])
            favorite_row[0].write(favorite.get("name", "정보 없음"))
            favorite_url = favorite.get("url", "")
            if favorite_url.startswith("http"):
                favorite_row[1].markdown(f"[{favorite_url}]({favorite_url})")
            else:
                favorite_row[1].write("URL 없음")
            favorite_row[2].write(favorite.get("deadline", "정보 없음"))
            if favorite_row[3].button("삭제", type="primary", key=f"delete_favorite_{favorite_url}"):
                st.session_state.favorites = [
                    item for item in st.session_state.favorites
                    if item.get("url") != favorite_url
                ]
                st.rerun()
    else:
        st.info("아직 찜한 공고가 없어요")


elif page == "활동 기록하기":
    st.header("활동 기록 추가하기")
    notice = st.session_state.pop("activity_notice", None)
    if notice:
        st.success(notice)

    form_version = st.session_state.activity_form_version
    with st.form(f"add_activity_form_{form_version}"):
        name = st.text_input("활동 이름 (필수)", key=f"activity_name_{form_version}")
        activity_type = st.radio("활동 종류 (필수)", ACTIVITY_TYPES, index=None, horizontal=True, key=f"activity_type_{form_version}")
        role_options = ["선택"] + all_roles()
        role = st.selectbox("대표 직군 (필수)", role_options, index=0, key=f"activity_role_{form_version}")
        description = st.text_area("활동 설명 (선택)", height=120, key=f"activity_description_{form_version}")
        st.markdown("**관련 역량 (1개 이상 필수)**")
        chosen_skills = []
        skill_columns = st.columns(3)
        for i, skill in enumerate(all_skills()):
            if skill_columns[i % 3].checkbox(skill, key=f"new_skill_{form_version}_{skill}"):
                chosen_skills.append(skill)
        custom_skill_text = st.text_input("Others: 보기에 없는 역량 추가 (쉼표로 구분)", key=f"new_custom_skills_{form_version}")
        submitted = st.form_submit_button("활동 저장", type="primary")

    if submitted:
        custom = split_tags(custom_skill_text)
        if not name.strip():
            st.warning("활동 이름을 입력해주세요.")
        elif activity_type is None:
            st.warning("활동 종류를 선택해주세요.")
        elif role == "선택":
            st.warning("대표 직군을 선택해주세요.")
        elif not chosen_skills and not custom:
            st.warning("관련 역량을 1개 이상 선택하거나 직접 추가해주세요.")

        else:
            for tag in custom:
                if tag not in st.session_state.custom_skills:
                    st.session_state.custom_skills.append(tag)
            st.session_state.activities.append({
                "id": str(uuid.uuid4()), "name": name.strip(), "activity_type": activity_type,
                "role": role, "skills": list(dict.fromkeys(chosen_skills + custom)), "description": description.strip(),
            })
            st.session_state.activity_notice = "활동 기록이 저장됐습니다."
            st.session_state.activity_form_version += 1
            st.rerun()

    if st.session_state.activities:
        st.divider()
        st.subheader("활동 기록 수정·삭제")
        labels = {a["id"]: f"{a['name']} · {a['activity_type']}" for a in st.session_state.activities}
        
        selected_id = st.selectbox(
            "수정할 활동",
            ["선택"] + list(labels),
            format_func=lambda item: "선택" if item == "선택" else labels[item],
            key="edit_activity_id",
        )

        if selected_id != "선택":
            activity = next(a for a in st.session_state.activities if a["id"] == selected_id)
            with st.form(f"edit_form_{selected_id}"):
                edit_name = st.text_input("활동 이름 (필수)", activity.get("name", ""))
                type_index = ACTIVITY_TYPES.index(activity["activity_type"]) if activity.get("activity_type") in ACTIVITY_TYPES else 0
                edit_type = st.radio("활동 종류 (필수)", ACTIVITY_TYPES, index=type_index, horizontal=True)
                role_options = all_roles()
                role_index = role_options.index(activity["role"]) if activity.get("role") in role_options else 0
                edit_role = st.selectbox("대표 직군 (필수)", role_options, index=role_index)
                edit_description = st.text_area("활동 설명 (선택)", activity.get("description", ""), height=120)
                edit_skills = st.multiselect("관련 역량 (1개 이상 필수)", all_skills(), default=[s for s in activity.get("skills", []) if s in all_skills()])
                edit_custom = st.text_input("기타 역량 (선택: 쉼표로 구분)", value=", ".join(s for s in activity.get("skills", []) if s not in all_skills()))
                save_column, delete_column = st.columns(2)

                with save_column:
                    save_edit = st.form_submit_button("수정하기", use_container_width=True)

                with delete_column:
                    delete_activity = st.form_submit_button("활동 삭제", type="primary", use_container_width=True)


            if save_edit:
                custom = split_tags(edit_custom)

                if not edit_name.strip():
                    st.error("활동 이름을 입력해주세요.")
                elif not edit_skills and not custom:
                    st.error("관련 역량을 1개 이상 선택하거나 직접 추가해주세요.")
                else:
                    for tag in custom:
                        if tag not in st.session_state.custom_skills:
                            st.session_state.custom_skills.append(tag)

                    activity.update({
                        "name": edit_name.strip(), "activity_type": edit_type, "role": edit_role,
                        "description": edit_description.strip(), "skills": list(dict.fromkeys(edit_skills + custom)),})

                    st.session_state.activity_notice = "활동 기록이 수정되었습니다."
                    st.rerun()

            elif delete_activity:
                st.session_state.pending_activity_delete_id = selected_id
                st.rerun()

            if st.session_state.get("pending_activity_delete_id") == selected_id:
                st.warning(f"‘{activity.get('name', '이 활동')}’ 활동을 정말 삭제하시겠습니까?")
                _, confirm_col, cancel_col, _ = st.columns([2, 1, 1, 2])
                if confirm_col.button("삭제하기",type="primary", key=f"confirm_activity_delete_{selected_id}", use_container_width=True,):
                    st.session_state.activities = [
                        item for item in st.session_state.activities
                        if item["id"] != selected_id
                        ]
                    del st.session_state["pending_activity_delete_id"]
                    st.rerun()
                if cancel_col.button("취소", key=f"cancel_activity_delete_{selected_id}", use_container_width=True,):
                    del st.session_state["pending_activity_delete_id"]
                    st.rerun()


elif page == "공고 찾기":
    st.header("나의 경험과 공고 매칭하기")
    st.write("나의 활동 내역과 관련된 채용 공고를 찾아보세요!")

    st.subheader("관심 직군")
    st.caption("관심 직군은 공고와 겹치는 경우 별도로 표시하며, 공고는 활동 경험만 고려됩니다.")
    interest_columns = st.columns(4)
    for i, role in enumerate(all_roles()):
        checked = interest_columns[i % 4].checkbox(
            role,
            value=role in st.session_state.interests,
            key=f"interest_{role}",
        )
        if checked and role not in st.session_state.interests:
            st.session_state.interests.append(role)
        elif not checked and role in st.session_state.interests:
            st.session_state.interests.remove(role)

    new_role = st.text_input("기타 직군 추가", key="new_interest_role")
    if st.button("직군 추가", key="add_interest_role") and new_role.strip():
        value = new_role.strip()
        if value not in st.session_state.custom_roles:
            st.session_state.custom_roles.append(value)
        if value not in st.session_state.interests:
            st.session_state.interests.append(value)
        st.rerun()

    search_criteria = list(st.session_state.interests)
    for activity in st.session_state.activities:
        if activity.get("role"):
            search_criteria.append(activity["role"])
        search_criteria.extend(activity.get("skills", []))
    search_criteria = list(dict.fromkeys(term for term in search_criteria if term))


    if not st.session_state.activities:
        st.info("활동을 1개 이상 기록해주세요.")
        
    elif search_criteria:
        st.caption("직군/역량 키워드: " + ", ".join(search_criteria))
    else:
        st.info("활동 기록을 입력해주세요.")

    if st.button("내 정보로 공고 찾기", type="primary", disabled=not search_criteria or not st.session_state.activities, key="auto_search"):
        with st.spinner("최신 공고 살펴보는 중..."):
            try:
                postings, pages_searched = crawl_linkareer()
                st.session_state.postings = rank_postings(
                    postings, st.session_state.activities
                )
                st.session_state.search_note = (
                    f"첫 {pages_searched}페이지에서 {len(postings)}개의 공고 확인 "
                    f"활동 직군 또는 역량과 겹치는 공고: {len(st.session_state.postings)}개"
                )
            except (RuntimeError, WebDriverException) as exc:
                st.session_state.postings = []
                st.session_state.search_note = f"검색이 실패했어요: {exc}"
        st.rerun()

    if st.session_state.search_note:
        st.caption(st.session_state.search_note)
    if st.session_state.postings:
        display_postings = rank_postings(
            st.session_state.postings, st.session_state.activities
        )
        for posting in display_postings:
            render_posting(posting, st.session_state.interests)
    elif search_criteria:
        if st.session_state.search_note.startswith("첫 "):
            st.info("활동 직군 또는 역량과 관련된 공고를 찾지 못했습니다.")