import asyncio, os, traceback
from dotenv import load_dotenv

load_dotenv()

import httpx

async def geocode(query: str):
    map_id = os.getenv("NAVER_MAP_CLIENT_ID", "")
    map_secret = os.getenv("NAVER_MAP_CLIENT_SECRET", "")
    print(f"map_id={map_id[:8]}... secret={map_secret[:8]}...")

    if map_id:
        async with httpx.AsyncClient(timeout=5) as client:
            r = await client.get(
                "https://maps.apigw.ntruss.com/map-geocode/v2/geocode",
                headers={"X-NCP-APIGW-API-KEY-ID": map_id, "X-NCP-APIGW-API-KEY": map_secret},
                params={"query": query},
            )
            print(f"Geocode status={r.status_code}")
            data = r.json()
            print(f"Geocode data={data}")
            addresses = data.get("addresses", [])
        if addresses:
            return {"lat": float(addresses[0]["y"]), "lng": float(addresses[0]["x"])}

    local_id = os.getenv("NAVER_CLIENT_ID", "")
    local_secret = os.getenv("NAVER_CLIENT_SECRET", "")
    async with httpx.AsyncClient(timeout=5) as client:
        r = await client.get(
            "https://openapi.naver.com/v1/search/local.json",
            headers={"X-Naver-Client-Id": local_id, "X-Naver-Client-Secret": local_secret},
            params={"query": query, "display": 1},
        )
        print(f"Local search status={r.status_code}")
        items = r.json().get("items", [])
    if items:
        return {"lat": int(items[0]["mapy"]) / 1e7, "lng": int(items[0]["mapx"]) / 1e7}
    return {"lat": None, "lng": None}

try:
    result = asyncio.run(geocode("gangnam"))
    print("결과:", result)
except Exception as e:
    traceback.print_exc()
