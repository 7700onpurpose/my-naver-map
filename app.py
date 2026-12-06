import os
import re
from bs4 import BeautifulSoup
import folium
from geopy.geocoders import ArcGIS
import pandas as pd
import requests
import streamlit as st
from streamlit_folium import st_folium

st.set_page_config(
    page_title="우리들의 공유 지도", page_icon="📍", layout="wide"
)

# =====================================================================
# [영구 저장 구역] 무료 서버가 재부팅되어도 사라지지 않게 보관할 링크 목록
# 웹사이트에서 추가한 뒤 하단 '백업 코드'를 복사해 여기에 붙여넣으면 영구 보존됩니다.
# =====================================================================
DEFAULT_NAVER_LINKS = [
    # 예시: "https://naver.me/xXXXXXXX",
]

# 구글 시트 연동 시 시트 A열 제목을 '링크'로 만들고 웹에 게시(CSV) 주소를 넣으세요.
GOOGLE_SHEET_CSV_URL = ""
# =====================================================================

DATA_FILE = "saved_places.csv"


# 1. 네이버 지도 공유 링크에서 장소명과 주소 자동 추출
@st.cache_data(show_spinner=False)
def parse_naver_link(url):
  headers = {
      "User-Agent": (
          "Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X)"
          " AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.6"
          " Mobile/15E148 Safari/604.1"
      )
  }
  try:
    resp = requests.get(
        url.strip(), headers=headers, allow_redirects=True, timeout=10
    )
    final_url = resp.url

    match = re.search(
        r"/(?:place|restaurant|cafe|hairshop|hospital|accommodation|beauty|nailshop)/(\d+)",
        final_url,
    )
    if not match:
      match = re.search(r"(?:pinId|id)=(\d+)", final_url)

    target_url = (
        f"https://m.place.naver.com/place/{match.group(1)}/home"
        if match
        else final_url
    )
    page_resp = requests.get(target_url, headers=headers, timeout=10)
    html = page_resp.text
    soup = BeautifulSoup(html, "html.parser")

    name = ""
    og_title = soup.find("meta", property="og:title")
    if og_title and og_title.get("content"):
      name = (
          og_title["content"]
          .replace(" : 네이버", "")
          .replace(" - 네이버 지도", "")
          .strip()
      )

    address = ""
    road_match = re.search(r'"roadAddress"\s*:\s*"([^"]+)"', html)
    addr_match = re.search(r'"address"\s*:\s*"([^"]+)"', html)
    if road_match:
      address = road_match.group(1)
    elif addr_match:
      address = addr_match.group(1)
    else:
      og_desc = soup.find("meta", property="og:description")
      if og_desc and og_desc.get("content"):
        desc = og_desc["content"].strip()
        if not desc.startswith("방문자 리뷰"):
          address = desc

    if "\\u" in address:
      address = address.encode("utf-8").decode("unicode_escape")
    if "\\u" in name:
      name = name.encode("utf-8").decode("unicode_escape")

    return name, address
  except Exception:
    return "", ""


# 2. 주소를 위도/경도 좌표로 변환
@st.cache_data(show_spinner=False)
def get_coordinates(address):
  if not address:
    return None, None
  geolocator = ArcGIS(timeout=10)
  try:
    location = geolocator.geocode(str(address))
    if location:
      return location.latitude, location.longitude
  except Exception:
    pass
  return None, None


# 3. 초기 데이터 불러오기
def init_data():
  columns = ["장소명", "주소", "메모", "링크", "위도", "경도"]

  if GOOGLE_SHEET_CSV_URL.strip():
    sheet_df = pd.read_csv(GOOGLE_SHEET_CSV_URL.strip()).fillna("")
    rows = []
    for _, r in sheet_df.iterrows():
      link = str(r.get("링크", "")).strip()
      if not link:
        continue
      name = str(r.get("장소명", "")).strip()
      addr = str(r.get("주소", "")).strip()
      memo = str(r.get("메모", "")).strip()
      if not name or not addr:
        p_name, p_addr = parse_naver_link(link)
        name = name or p_name
        addr = addr or p_addr
      lat, lon = get_coordinates(addr)
      rows.append([name, addr, memo, link, lat, lon])
    return pd.DataFrame(rows, columns=columns)

  if os.path.exists(DATA_FILE):
    return pd.read_csv(DATA_FILE).fillna("")

  rows = []
  for link in DEFAULT_NAVER_LINKS:
    if link.strip():
      name, addr = parse_naver_link(link)
      lat, lon = get_coordinates(addr)
      rows.append([name, addr, "", link.strip(), lat, lon])
  df = pd.DataFrame(rows, columns=columns)
  df.to_csv(DATA_FILE, index=False)
  return df


if "places_df" not in st.session_state:
  st.session_state.places_df = init_data()

if "manual_fallback" not in st.session_state:
  st.session_state.manual_fallback = None

# --- 화면 구성 시작 ---
st.title("📍 링크 붙여넣기로 만드는 공유 지도")
st.caption(
    "네이버 지도에서 복사한 공유 링크(naver.me 등)를 붙여넣으면 자동으로"
    " 지도에 표시됩니다."
)

with st.container(border=True):
  col1, col2, col3 = st.columns([3, 2, 1])
  with col1:
    input_url = st.text_input(
        "네이버 지도 링크 붙여넣기",
        placeholder="https://naver.me/...",
        label_visibility="collapsed",
    )
  with col2:
    input_memo = st.text_input(
        "한줄 메모 (선택)",
        placeholder="한줄 메모 (선택 입력)",
        label_visibility="collapsed",
    )
  with col3:
    add_btn = st.button(
        "지도에 추가", type="primary", use_container_width=True
    )

  if add_btn:
    clean_url = input_url.strip()
    if not clean_url.startswith("http"):
      st.error("올바른 네이버 지도 링크(http로 시작)를 붙여넣어 주세요.")
    elif clean_url in st.session_state.places_df["링크"].values:
      st.warning("이미 지도에 등록된 링크입니다.")
    else:
      with st.spinner("네이버 지도에서 장소 정보를 가져오는 중..."):
        name, addr = parse_naver_link(clean_url)
        lat, lon = get_coordinates(addr)

      if name and lat is not None and lon is not None:
        new_row = pd.DataFrame(
            [[name, addr, input_memo.strip(), clean_url, lat, lon]],
            columns=["장소명", "주소", "메모", "링크", "위도", "경도"],
        )
        st.session_state.places_df = pd.concat(
            [st.session_state.places_df, new_row], ignore_index=True
        )
        st.session_state.places_df.to_csv(DATA_FILE, index=False)
        st.session_state.manual_fallback = None
        st.rerun()
      else:
        st.session_state.manual_fallback = {
            "url": clean_url,
            "name": name,
            "addr": addr,
            "memo": input_memo.strip(),
        }

  if st.session_state.manual_fallback:
    fb = st.session_state.manual_fallback
    st.warning(
        "네이버 보안 정책으로 이 링크의 주소를 자동으로 읽지 못했습니다."
        " 아래에 장소명과 주소만 한 번 적어주시면 링크와 함께 등록됩니다."
    )
    f_col1, f_col2, f_col3 = st.columns([2, 3, 1])
    with f_col1:
      fb_name = st.text_input(
          "장소명", value=fb["name"], placeholder="예: 성수 어니언"
      )
    with f_col2:
      fb_addr = st.text_input(
          "주소",
          value=fb["addr"],
          placeholder="예: 서울 성동구 아차산로9길 8",
      )
    with f_col3:
      st.write("")
      st.write("")
      if st.button("직접 등록", use_container_width=True):
        lat, lon = get_coordinates(fb_addr)
        if fb_name and lat is not None:
          new_row = pd.DataFrame(
              [[fb_name, fb_addr, fb["memo"], fb["url"], lat, lon]],
              columns=["장소명", "주소", "메모", "링크", "위도", "경도"],
          )
          st.session_state.places_df = pd.concat(
              [st.session_state.places_df, new_row], ignore_index=True
          )
          st.session_state.places_df.to_csv(DATA_FILE, index=False)
          st.session_state.manual_fallback = None
          st.rerun()
        else:
          st.error("장소명과 정확한 도로명/지번 주소를 입력해 주세요.")

df = st.session_state.places_df
map_df = df[
    pd.to_numeric(df["위도"], errors="coerce").notna()
    & pd.to_numeric(df["경도"], errors="coerce").notna()
]

if not map_df.empty:
  center_lat = pd.to_numeric(map_df["위도"]).mean()
  center_lon = pd.to_numeric(map_df["경도"]).mean()

  m = folium.Map(location=[center_lat, center_lon], zoom_start=12)

  for _, row in map_df.iterrows():
    popup_html = f"""
        <div style="width:210px; font-family: 'Malgun Gothic', sans-serif; line-height:1.4;">
            <strong style="font-size:15px; color:#222;">{row['장소명']}</strong><br>
            <span style="font-size:12px; color:#555;">{row['메모']}</span><br>
            <span style="font-size:11px; color:#888;">{row['주소']}</span><br><br>
            <a href="{row['링크']}" target="_blank" 
               style="display:inline-block; padding:6px 12px; background-color:#03C75A; color:white; 
                      text-decoration:none; border-radius:5px; font-size:12px; font-weight:bold;">
               네이버 지도에서 보기 ↗
            </a>
        </div>
        """
    folium.Marker(
        location=[float(row["위도"]), float(row["경도"])],
        popup=folium.Popup(popup_html, max_width=250),
        tooltip=row["장소명"],
        icon=folium.Icon(color="green", icon="info-sign"),
    ).add_to(m)

  st_folium(m, width="100%", height=500, returned_objects=[])
else:
  st.info(
      "아직 등록된 장소가 없습니다. 위 입력창에 네이버 지도 링크를"
      " 붙여넣어 보세요!"
  )

st.divider()

st.subheader(f"📋 공유된 장소 목록 ({len(df)}곳)")
if not df.empty:
  st.dataframe(
      df[["장소명", "메모", "주소", "링크"]],
      column_config={
          "링크": st.column_config.LinkColumn(
              "네이버 지도",
              display_text="네이버 지도 열기 ↗",
          )
      },
      hide_index=True,
      use_container_width=True,
  )

  with st.expander("💾 추가한 링크 영구 보존하기 (서버 재부팅 대비 백업)"):
    st.caption(
        "무료 호스팅 서버는 하루 정도 접속이 없으면 초기화될 수 있습니다."
        " 아래 코드를 복사해 GitHub의 app.py 상단 DEFAULT_NAVER_LINKS에"
        " 붙여넣으면 영구 저장됩니다."
    )
    links_str = "\n".join([f'    "{l}",' for l in df["링크"].tolist()])
    st.code(f"DEFAULT_NAVER_LINKS = [\n{links_str}\n]", language="python")
