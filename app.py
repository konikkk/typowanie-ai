import time
import google.generativeai as genai
import requests
import streamlit as st

st.set_page_config(page_title="ScoreLab AI – Piłka & UFC", page_icon="🏆", layout="centered")
st.title("🏆 MASZYNKA DO PIENIEDZY")
st.caption("Wersja testowa – predykcje Top 5 lig piłkarskich oraz UFC")

LEAGUES = {
    "Premier League": "PL",
    "La Liga": "PD",
    "Serie A": "SA",
    "Bundesliga": "BL1",
    "Ligue 1": "FL1",
}


@st.cache_data(ttl=1800)
def list_gemini_models(gemini_key: str) -> list[str]:
    genai.configure(api_key=gemini_key)
    models = []
    for m in genai.list_models():
        methods = getattr(m, "supported_generation_methods", []) or []
        if "generateContent" in methods:
            models.append(m.name.replace("models/", ""))
    return models


def ask_gemini(
    gemini_key: str,
    prompt: str,
    model_name: str = "gemini-3.5-flash-lite",
    fallback_models: list[str] | None = None,
) -> str:
    genai.configure(api_key=gemini_key)
    gen_config = {"max_output_tokens": 900, "temperature": 0.4}

    candidates = [model_name]
    if fallback_models:
        for m in fallback_models:
            if m != model_name and m not in candidates:
                candidates.append(m)

    last_error = None
    for candidate in candidates[:3]:
        model = genai.GenerativeModel(candidate)
        for attempt in range(2):
            try:
                response = model.generate_content(
                    prompt,
                    generation_config=gen_config,
                    request_options={"timeout": 25},
                )
                text = getattr(response, "text", None)
                if text and text.strip():
                    return text
                raise RuntimeError("Model zwrócił pustą odpowiedź.")
            except Exception as e:
                last_error = e
                msg = str(e)
                if "404" in msg or "400" in msg or "API_KEY_INVALID" in msg:
                    break
                if attempt == 0:
                    time.sleep(1)

    raise RuntimeError(f"Błąd Gemini ({model_name}): {last_error}")


def get_api_keys():
    """Pobiera klucze ze Streamlit Secrets (na chmurze) lub z panelu bocznego (lokalnie)."""
    fd_key = st.secrets.get("FOOTBALL_DATA_KEY", "") if hasattr(st, "secrets") else ""
    gemini_key = st.secrets.get("GEMINI_API_KEY", "") if hasattr(st, "secrets") else ""
    available_models: list[str] = []

    with st.sidebar:
        st.header("⚙️ Konfiguracja")
        if not fd_key:
            fd_key = st.text_input("Klucz football-data.org", type="password")
        else:
            st.success("football-data.org: połączono")

        if not gemini_key:
            gemini_key = st.text_input("Klucz Google Gemini API", type="password")
        else:
            st.success("Google Gemini API: połączono")

        clean_gemini = gemini_key.strip()
        if clean_gemini:
            try:
                all_models = list_gemini_models(clean_gemini)
                text_models = [
                    m
                    for m in all_models
                    if m.startswith("gemini-")
                    and not any(
                        x in m
                        for x in ["tts", "live", "audio", "image", "embedding", "veo", "imagen"]
                    )
                ]
                options = text_models if text_models else all_models
                available_models = options

                default_idx = 0
                for preferred in [
                    "gemini-3.5-flash-lite",
                    "gemini-4-hydrogen",
                    "gemini-3.8-flash",
                ]:
                    if preferred in options:
                        default_idx = options.index(preferred)
                        break

                selected_model = st.selectbox(
                    "Model Gemini:",
                    options=options if options else ["gemini-3.5-flash-lite"],
                    index=default_idx,
                )
            except Exception as e:
                st.caption(f"Nie udało się pobrać listy modeli: {e}")
                selected_model = "gemini-3.5-flash-lite"
        else:
            selected_model = "gemini-3.5-flash-lite"

    return fd_key.strip(), clean_gemini, selected_model, available_models


@st.cache_data(ttl=600)
def get_league_data(league_code: str, api_key: str):
    headers = {"X-Auth-Token": api_key}
    base = "https://api.football-data.org/v4/competitions"

    matches_res = requests.get(
        f"{base}/{league_code}/matches?status=SCHEDULED",
        headers=headers,
        timeout=15,
    )
    matches_res.raise_for_status()
    matches = matches_res.json().get("matches", [])[:20]

    standings_res = requests.get(
        f"{base}/{league_code}/standings",
        headers=headers,
        timeout=15,
    )
    standings_res.raise_for_status()
    standings_data = standings_res.json().get("standings", [])
    total_table = standings_data[0].get("table", []) if standings_data else []

    return matches, total_table


fd_key, gemini_key, selected_model, available_models = get_api_keys()

mode = st.radio(
    "Wybierz dyscyplinę:",
    ["⚽ Piłka nożna (Top 5 lig)", "🥊 UFC / MMA"],
    horizontal=True,
)

# --- TRYB 1: PIŁKA NOŻNA ---
if mode == "⚽ Piłka nożna (Top 5 lig)":
    selected_league_name = st.selectbox("Wybierz ligę:", list(LEAGUES.keys()))
    league_code = LEAGUES[selected_league_name]

    if not fd_key:
        st.info("Podaj klucz `football-data.org` w panelu bocznym lub w Secrets aplikacji, aby wczytać mecze.")
    else:
        try:
            matches, table = get_league_data(league_code, fd_key)

            table_lookup = {}
            for row in table:
                team_name = row["team"]["name"]
                table_lookup[team_name] = (
                    f"Poz. {row['position']} | M: {row['playedGames']} | "
                    f"W-R-P: {row['won']}-{row['draw']}-{row['lost']} | "
                    f"Bramki: {row['goalsFor']}:{row['goalsAgainst']} | Pkt: {row['points']}"
                )

            match_options = {
                f"{m['homeTeam']['name']} vs {m['awayTeam']['name']} ({m['utcDate'][:10]})": m
                for m in matches
            }

            if not match_options:
                st.warning("Brak zaplanowanych meczów dla tej ligi w API.")
            else:
                chosen_label = st.selectbox("Wybierz mecz:", list(match_options.keys()))
                chosen_match = match_options[chosen_label]
                home = chosen_match["homeTeam"]["name"]
                away = chosen_match["awayTeam"]["name"]

                notes = st.text_area(
                    "Twoje notatki przedmeczowe (kontuzje, składy, kursy, forma – opcjonalnie)",
                    placeholder="np. Gospodarze bez kluczowego pomocnika, goście po serii 3 zwycięstw...",
                )

                if st.button("🔮 Generuj analizę meczu", use_container_width=True):
                    if not gemini_key:
                        st.error("Brak klucza Google Gemini API.")
                    else:
                        with st.spinner("Analizuję tabelę, mecz i notatki..."):
                            home_stats = table_lookup.get(home, "Brak wpisu w tabeli")
                            away_stats = table_lookup.get(away, "Brak wpisu w tabeli")

                            prompt = f"""
                            Jesteś analitykiem piłkarskim. Przygotuj zwięzłą, rzetelną analizę meczu: {home} vs {away} ({selected_league_name}).

                            Dane z tabeli ligowej:
- {home}: {home_stats}
- {away}: {away_stats}

                            Dodatkowe notatki / kontekst:
                            {notes.strip() if notes.strip() else "Brak dodatkowych notatek."}

                            Odpowiedz po polsku w punktach:
1. Główny typ (1X2)
2. Szacowane prawdopodobieństwo: {home} X% | Remis Y% | {away} Z%
3. Przewidywany dokładny wynik
4. Bramki: Powyżej/Poniżej 2.5 gola oraz BTTS (Tak/Nie)
5. Uzasadnienie i ryzyka (wprost zaznacz, jeśli brakuje danych o kontuzjach, składach lub xG)
                            """
                            output = ask_gemini(
                                gemini_key,
                                prompt,
                                model_name=selected_model,
                                fallback_models=available_models,
                            )
                            st.success("Gotowe!")
                            st.markdown(output)

        except requests.HTTPError as e:
            st.error(f"Błąd połączenia z football-data.org (sprawdź klucz lub limit 10 zapytań/min): {e}")
        except Exception as e:
            st.error(f"Wystąpił błąd: {e}")

# --- TRYB 2: UFC / MMA ---
else:
    event_name = st.text_input("Gala / kategoria wagowa (opcjonalnie)", placeholder="np. UFC 315, waga lekka")
    col1, col2 = st.columns(2)
    with col1:
        fighter1 = st.text_input("Zawodnik 1", placeholder="np. Islam Makhachev")
    with col2:
        fighter2 = st.text_input("Zawodnik 2", placeholder="np. Arman Tsarukyan")

    ufc_notes = st.text_area(
        "Kontekst walki (ważenie, zbijanie wagi, kontuzje, kursy, ostatnie walki – opcjonalnie)",
        placeholder="np. Obaj zrobili wagę bez problemu, zawodnik 1 po 10 miesiącach przerwy...",
    )

    if st.button("🥊 Generuj analizę walki UFC", use_container_width=True):
        if not gemini_key:
            st.error("Brak klucza Google Gemini API.")
        elif not fighter1.strip() or not fighter2.strip():
            st.warning("Wpisz obu zawodników.")
        else:
            with st.spinner("Analizuję zestawienie i style walki..."):
                prompt = f"""
                Jesteś analitykiem MMA / UFC. Przeanalizuj walkę: {fighter1.strip()} vs {fighter2.strip()} ({event_name.strip() if event_name.strip() else "UFC"}).

                Dodatkowe informacje / kontekst:
                {ufc_notes.strip() if ufc_notes.strip() else "Brak dodatkowych informacji."}

                Odpowiedz po polsku w punktach:
1. Typowany zwycięzca
2. Szacowane szanse: {fighter1.strip()} X% vs {fighter2.strip()} Y%
3. Najbardziej prawdopodobna metoda zwycięstwa (KO/TKO, Poddanie, Decyzja sędziowska)
4. Pojedynek stylów (stójka, zapasy, parter, kardio, warunki fizyczne)
5. Czynniki ryzyka i X-Factor (wprost zaznacz, jeśli nie masz potwierdzonych świeżych newsów z ważenia lub obozów)
                """
                output = ask_gemini(
                    gemini_key,
                    prompt,
                    model_name=selected_model,
                    fallback_models=available_models,
                )
                st.success("Gotowe!")
                st.markdown(output)
