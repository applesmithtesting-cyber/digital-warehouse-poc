import os
import datetime
import json
import requests
import streamlit as st
import pandas as pd
import matplotlib.pyplot as plt

st.set_page_config(page_title="Digital Warehouse Prototype", page_icon="📦", layout="centered")

st.title("📦 Digital Warehouse — PoC (Shippo via REST)")
st.write(
    "Turn shipping time into storage capacity. This prototype compares fast vs. slower services and "
    "recommends a slower, cheaper option if it still meets your SLA. Uses Shippo's REST API directly for reliability."
)

# -------- Sidebar controls --------
with st.sidebar:
    st.header("API & Planning")
    api_key = st.text_input(
        "Shippo API Key (test key)", value=os.getenv("SHIPPO_API_KEY", ""), type="password"
    )
    sla_days = st.number_input("SLA (max days to arrival)", min_value=1, max_value=30, value=6)
    st.caption("We'll only select services with estimated days ≤ SLA.")

st.subheader("Addresses")
col1, col2 = st.columns(2)

with col1:
    st.markdown("**From (Origin)**")
    from_name = st.text_input("Name (From)", value="Sender Warehouse")
    from_street1 = st.text_input("Street 1 (From)", value="215 Clayton St.")
    from_city = st.text_input("City (From)", value="San Francisco")
    from_state = st.text_input("State (From)", value="CA")
    from_zip = st.text_input("ZIP (From)", value="94117")
    from_country = st.text_input("Country (From, ISO)", value="US")

with col2:
    st.markdown("**To (Destination)**")
    to_name = st.text_input("Name (To)", value="Customer")
    to_street1 = st.text_input("Street 1 (To)", value="6512 Greene Rd.")
    to_city = st.text_input("City (To)", value="Woodridge")
    to_state = st.text_input("State (To)", value="IL")
    to_zip = st.text_input("ZIP (To)", value="60517")
    to_country = st.text_input("Country (To, ISO)", value="US")

st.subheader("Parcel")
pcol1, pcol2, pcol3, pcol4 = st.columns(4)
with pcol1:
    length = st.text_input("Length", value="5")
with pcol2:
    width = st.text_input("Width", value="5")
with pcol3:
    height = st.text_input("Height", value="5")
with pcol4:
    weight = st.text_input("Weight", value="2")

ucol1, ucol2 = st.columns(2)
with ucol1:
    distance_unit = st.selectbox("Distance Unit", options=["in", "cm"], index=0)
with ucol2:
    mass_unit = st.selectbox("Mass Unit", options=["lb", "oz", "kg", "g"], index=0)

st.markdown("---")

def normalize_rate_record(rate: dict, sla_days: int):
    provider = rate.get("provider") or rate.get("carrier") or "Unknown"
    servicelevel = rate.get("servicelevel") or {}
    service_name = servicelevel.get("name") or rate.get("service") or "Unknown"
    amount_raw = rate.get("amount") or rate.get("price") or "0"
    try:
        amount = float(amount_raw)
    except Exception:
        amount = 0.0
    est_raw = rate.get("estimated_days", None)
    try:
        est_days = int(est_raw) if est_raw is not None else None
    except Exception:
        est_days = None
    today = datetime.date.today()
    arrival_date = (today + datetime.timedelta(days=est_days)) if est_days is not None else None
    meets_sla = (est_days is not None) and (est_days <= sla_days)
    return {
        "Carrier": provider,
        "Service": service_name,
        "Cost ($)": round(amount, 2),
        "Est Days": est_days,
        "Meets SLA": meets_sla,
        "Est Arrival": arrival_date,
    }

def build_df_from_rates(rates, sla_days: int) -> pd.DataFrame:
    rows = [normalize_rate_record(r, sla_days) for r in rates]
    if not rows:
        return pd.DataFrame(columns=["Carrier", "Service", "Cost ($)", "Est Days", "Meets SLA", "Est Arrival"])
    return pd.DataFrame(rows).sort_values(by=["Cost ($)"], ascending=True)

def shippo_rest_create_shipment_and_get_rates(api_key: str, address_from: dict, address_to: dict, parcel: dict):
    if not api_key:
        raise RuntimeError("Missing Shippo API key")
    headers = {
        "Authorization": f"ShippoToken {api_key}",
        "Content-Type": "application/json",
    }
    shipment_body = {
        "address_from": address_from,
        "address_to": address_to,
        "parcels": [parcel],
        "async": False
    }
    # Create shipment
    resp = requests.post("https://api.goshippo.com/shipments", headers=headers, data=json.dumps(shipment_body), timeout=60)
    if resp.status_code >= 300:
        raise RuntimeError(f"Create shipment failed ({resp.status_code}): {resp.text}")
    shipment = resp.json()
    # Try to read rates from shipment; otherwise query explicitly
    rates = shipment.get("rates")
    if not rates:
        sid = shipment.get("object_id") or shipment.get("objectId") or shipment.get("id")
        if not sid:
            raise RuntimeError("Shipment created but no object_id found.")
        r = requests.get(f"https://api.goshippo.com/shipments/{sid}/rates", headers=headers, timeout=60)
        if r.status_code >= 300:
            raise RuntimeError(f"Get rates failed ({r.status_code}): {r.text}")
        rates = r.json().get("results") or r.json().get("data") or r.json().get("rates")
    if not rates:
        raise RuntimeError("No rates returned from Shippo for this shipment.")
    return shipment, rates

colA, colB = st.columns([1, 1])
with colA:
    fetch_live = st.button("🔍 Fetch Live Rates (Shippo)")
with colB:
    use_mock = st.checkbox("Use Mock Data (no API)", value=False)

address_from = {
    "name": from_name,
    "street1": from_street1,
    "city": from_city,
    "state": from_state,
    "zip": from_zip,
    "country": from_country,
    "phone": "5551234567",
    "email": "sender@example.com",
}
address_to = {
    "name": to_name,
    "street1": to_street1,
    "city": to_city,
    "state": to_state,
    "zip": to_zip,
    "country": to_country,
    "phone": "5559876543",
    "email": "customer@example.com",
}
parcel = {
    "length": str(length),
    "width": str(width),
    "height": str(height),
    "distance_unit": distance_unit,
    "weight": str(weight),
    "mass_unit": mass_unit,
}

df = None
if use_mock:
    mock_rates = [
        {"provider": "UPS", "servicelevel": {"name": "Next Day Air"}, "amount": "28.00", "estimated_days": 1},
        {"provider": "UPS", "servicelevel": {"name": "2nd Day Air"}, "amount": "20.00", "estimated_days": 2},
        {"provider": "UPS", "servicelevel": {"name": "Ground"}, "amount": "12.00", "estimated_days": 5},
        {"provider": "USPS", "servicelevel": {"name": "Priority Mail"}, "amount": "10.50", "estimated_days": 5},
    ]
    df = build_df_from_rates(mock_rates, sla_days)
elif fetch_live:
    try:
        shipment, live_rates = shippo_rest_create_shipment_and_get_rates(api_key, address_from, address_to, parcel)
        df = build_df_from_rates(live_rates, sla_days)
    except Exception as e:
        st.error(f"Error fetching rates from Shippo: {e}")

if df is not None and not df.empty:
    st.subheader("Available Options")
    st.dataframe(df, use_container_width=True)

    eligible = df[df["Meets SLA"] == True].copy()
    if not eligible.empty:
        best = eligible.sort_values(by=["Cost ($)"], ascending=True).iloc[0]
        st.success(
            f"**Recommended Plan:** {best['Carrier']} {best['Service']} — "
            f"${best['Cost ($)']}, {int(best['Est Days']) if best['Est Days'] is not None else '?'} days (Meets SLA)"
        )
        df_fast = df.dropna(subset=["Est Days"]).sort_values(by=["Est Days", "Cost ($)"])
        if not df_fast.empty:
            fastest = df_fast.iloc[0]
            if pd.notnull(best["Est Days"]) and pd.notnull(fastest["Est Days"]):
                virtual_days = int(best["Est Days"] - fastest["Est Days"])
                savings = float(fastest["Cost ($)"] - best["Cost ($)"])
                c1, c2 = st.columns(2)
                with c1:
                    st.metric(label="Virtual Storage Days Created", value=f"{virtual_days} days")
                with c2:
                    st.metric(label="Savings vs Fastest", value=f"${savings:.2f}")
        plot_df = df.dropna(subset=["Est Days"]).copy()
        if not plot_df.empty:
            fig, ax = plt.subplots()
            ax.scatter(plot_df["Est Days"], plot_df["Cost ($)"])
            ax.set_xlabel("Estimated Days")
            ax.set_ylabel("Cost ($)")
            ax.set_title("Cost vs. Estimated Days")
            st.pyplot(fig)
    else:
        st.warning("No options meet the SLA. Try increasing the SLA days or adjusting addresses/parcel.")
elif df is not None and df.empty:
    st.warning("No rates returned. Check addresses/parcel or try Mock Data.")
else:
    st.info("Click **Fetch Live Rates** or enable **Use Mock Data** to see a demo.")
