---
marp: true
theme: default
paginate: true
size: 16:9
style: |
  section { font-family: Arial, Helvetica, sans-serif; font-size: 30px; padding: 48px 66px; }
  h1 { font-size: 1.55em; color: #173a53; }
  h2 { font-size: 1.13em; color: #173a53; }
  strong { color: #087e79; }
  table { font-size: 0.83em; }
  th { background: #e7f1f3; }
  section small { font-size: 0.62em; }
  code { font-size: 0.78em; }
  section.center { text-align: center; }
---

# Symulacja ruchu rowerowego na Grzegórzkach

## Model ABM + DES, kalibracja i walidacja

**Cel:** symulacja indywidualnych podróży na rzeczywistej sieci rowerowej i analiza wpływu wyboru tras na rozkład ruchu.

- Graf OSM wzbogacony danymi ZTP: **614 węzłów i 1296 skierowanych krawędzi** po filtracji.
- Dwa liczniki: **Kotlarska i Grzegórzecka**.
- Działający silnik zdarzeniowy, model popytu, kalibracja OD oraz walidacja czasowa na danych z 2025 r.

---

# Wybrana metoda: ABM + DES

**ABM (model agentowy)**
- Rowerzysta ma własny początek, cel, czas startu, prędkość i trasę.
- Stan agenta: `waiting → riding → arrived`.

**DES (symulacja zdarzeniowa)**
- Jedna kolejka priorytetowa `heapq` obsługuje zdarzenia w kolejności czasu.
- Start → wejście na odcinek → ewentualne minięcie licznika → wyjście z odcinka → kolejny odcinek lub cel.
- Czas przejazdu odcinka = **długość / prędkość**.

<small>Silnik: src/simulator.py. Model nie uwzględnia interakcji między rowerzystami, korków ani sygnalizacji.</small>

---

# Eksperyment demonstracyjny

- **1200** podróży rozpoczynanych w godzinie 8:00–9:00 oraz **300** w rozgrzewce 7:45–8:00.
- Identyczny syntetyczny popyt OD i losowania w obu wariantach.
- Trasy wyznaczane algorytmem Dijkstry.

| Strategia | Koszt odcinka |
|---|---|
| `shortest` | Długość odcinka |
| `infrastructure_preferred` | 0,90 × długość dla infrastruktury rowerowej; inaczej długość |

**Mnożnik 0,90** zmienia wybór trasy, nie rzeczywisty czas przejazdu odcinka.

<small>Eksperyment przed kalibracją popytu: results/alpha_verification/summary.json.</small>

---

<!-- _class: center -->
# Rozkład ruchu na grafie

![height:490px](prezentacja_04/img/mapy_ruchu.png)

<small>Porównanie liczby przejazdów po krawędziach w godzinie 8:00–9:00 — eksperyment demonstracyjny.</small>

---

# Animacja symulacji

![bg right:64% contain](../results/alpha_des/animation.gif)

- Niebieskie punkty: aktywni rowerzyści.
- Czerwone znaczniki: liczniki.
- Zegar pokazuje czas symulacji.

<small>Animacja demonstracyjna DES, nie animacja końcowej walidacji. W PDF może być widoczna tylko jedna klatka.</small>

---

# Ruch w czasie

![bg right:53% contain](prezentacja_04/img/aktywni_rowerzysci.png)

- Wykres przedstawia liczbę agentów będących aktualnie w podróży.
- Rozgrzewka zapobiega rozpoczęciu pomiaru przy pustej sieci.
- Po 9:00 kończą się ostatnie przejazdy; nie rozpoczynają się nowe.

<small>Eksperyment demonstracyjny z 1500 agentami.</small>

---

# Wyniki eksperymentu demonstracyjnego

![bg right:45% contain](prezentacja_04/img/przejazdy_liczniki.png)

| Licznik | Najkrótsza | Preferencja |
|---|---:|---:|
| Kotlarska | 83 | 118 |
| Grzegórzecka | 273 | 332 |

- **369 z 1500** agentów (24,6%) zmieniło trasę.
- Średni czas: 4,834 vs 4,849 min.
- Wszystkie podróże ukończone; weryfikacja przebiegu tras i zdarzeń zaliczona.

<small>Wyniki pokazują wpływ trasowania, a nie dopasowanie do pomiarów.</small>

---

# Dane i przygotowanie kalibracji

- Dane pomiarowe z dwóch liczników z lat **2023–2025**: zestawienia dzienne i miesięczne oraz profile godzinowe.
- **20/20** kontroli jakości danych i grafu zaliczonych.
- Jeden graf, jedna mapa liczników i jeden silnik dla kalibracji oraz walidacji.

| Zbiór | Przeznaczenie |
|---|---|
| 2023–2024 | Dopasowanie popytu i udziału grupy OD |
| 2025 | Walidacja czasowa końcowego pipeline'u |

<small>Główne okno: dni robocze, 8:00–9:00; rozgrzewka 15 min. Przyjęto, że liczniki sumują oba kierunki.</small>

---

# Model całkowitego popytu

![bg right:56% contain](../reports/figures/demand_validation_2025.png)

- Model sezonowy: średnia historyczna dla miesiąca, typu dnia i godziny.
- Baseline: typ dnia i godzina, bez miesiąca.

| Model | WAPE |
|---|---:|
| Baseline | 39,20% |
| Sezonowy | **12,93%** |

<small>2025, dni robocze, 8:00. Popyt oznacza tutaj sumę przejazdów przez oba liczniki, nie liczbę unikalnych rowerzystów.</small>

---

# Kalibracja rozkładu podróży OD

OD (origin–destination) opisuje początek i cel podróży.

- 6 stref → 30 skierowanych par OD; macierz obserwacji ma rząd 2.
- Dwa liczniki nie pozwalają wyznaczyć pełnej macierzy OD.
- Pary podzielono na dwie grupy: częściej prowadzące przez Kotlarską oraz pozostałe.
- Przeszukano udziały pierwszej grupy od 40% do 75% (krok 2,5 p.p., 10 realizacji na konfigurację).
- Najlepszy wynik w badanym zakresie: **75% podróży w pierwszej grupie OD**.

<small>75% jest granicą przeszukanego zakresu, nie dowodem znalezienia globalnego optimum.</small>

---

# Od prognozy popytu do symulacji

- Udział Kotlarskiej w pomiarach treningowych: **59,14%**.
- Udział Kotlarskiej w skalibrowanej symulacji: **56,78%**.
- Średnio **0,2029 przejazdu przez liczniki na agenta** rozpoczynającego podróż w godzinie pomiarowej (z uwzględnieniem rozgrzewki).

Liczba agentów na godzinę:

**N = round(prognozowana suma przejazdów / 0,2029)**

Przykład: październik 2025 — prognoza 299 przejazdów → **1474 agentów/h** + rozgrzewka.

<small>Końcowy model używa strategii shortest oraz udziału grupy OD równego 0,75.</small>

---

# Walidacja końcowa — 2025

![bg right:60% contain](../reports/figures/final_validation_2025.png)

- 12 miesięcznych profili dla dni roboczych, 8:00–9:00.
- 30 realizacji DES dla każdego miesiąca (łącznie 360 konfiguracji miesiąc–seed).
- Porównanie pomiaru ze średnią symulacji.
- Zacieniowany obszar: percentyle 5–95% realizacji.

<small>Parametry końcowego pipeline'u nie są ponownie dopasowywane do 2025 r.; ten rok był jednak wykorzystywany we wcześniejszych eksperymentach.</small>

---

# Wyniki walidacji

| Licznik | MAE | RMSE | WAPE |
|---|---:|---:|---:|
| Kotlarska | 19,79 | 26,24 | 13,88% |
| Grzegórzecka | 13,71 | 15,69 | 12,03% |
| Suma obu liczników | 32,81 | 40,24 | **12,79%** |

- MAE i RMSE: błędy liczby przejazdów na godzinę.
- WAPE: suma błędów bezwzględnych / suma pomiarów.
- Dla sumy liczników średnie przeszacowanie wynosi 5,33 przejazdu/h.
- Największe odchylenie sumy: lipiec (346 w pomiarze, 425,33 w symulacji).

<small>Walidacja czasowa na dwóch licznikach nie potwierdza poprawności rozkładu ruchu na całej sieci.</small>

---

# Porównanie strategii po kalibracji OD

**1000 agentów/h**, udział grupy OD 75%, rozgrzewka 15 min, 5 realizacji na okres. Porównanie na tych samych losowaniach.

| Okres | Strategia | Kotlarska | Grzegórzecka | WAPE |
|---|---|---:|---:|---:|
| X 2025 | Pomiar | 126 | 116 | — |
| X 2025 | Najkrótsza | 122,2 | 88,2 | 16,20% |
| X 2025 | Preferencja | 135,0 | 172,8 | 27,69% |
| XI 2025 | Pomiar | 87 | 81 | — |
| XI 2025 | Najkrótsza | 108,2 | 87,2 | 16,31% |
| XI 2025 | Preferencja | 119,6 | 168,4 | 71,43% |

<small>WAPE uśredniono po realizacjach. Eksperyment ze stałym N, odrębny od końcowej walidacji z sezonowym popytem. Najkrótsza trasa wypada lepiej w obu badanych okresach.</small>

---

# Wnioski i dalsze kroki

**Zrealizowano:**
- Wspólny silnik ABM + DES, weryfikację i wizualizację ruchu.
- Model sezonowy popytu, kalibrację zagregowanego OD i walidację na 2025 r.
- Porównanie dwóch strategii trasowania na skalibrowanym rozkładzie OD.

**Ograniczenia i dalsze prace:**
- Tylko dwa liczniki, syntetyczne początki i cele, brak walidacji przestrzennej.
- Potwierdzenie mapowania liczników, rozszerzenie zakresu kalibracji OD.
- Migracja scenariuszy zamknięcia i poprawy infrastruktury do DES; wcześniejsze wyniki tych scenariuszy są historyczne.

---

# Odtwarzanie wyników

Z katalogu głównego repozytorium:

```bash
python src/run_alpha.py --trips-per-hour 1200 --preference 0.90 \
  --plot --output-dir results/alpha_verification
python src/animate_alpha.py --strategy shortest --trips-per-hour 1200
python calibration/src/final_pipeline.py
python calibration/src/calibrate_parameters.py --compare-strategies
```

<small>Źródła: results/alpha_verification/summary.json, calibration/results/processed/final_model_parameters.csv, demand_model_metrics.csv, sensitivity_analysis.csv, final_validation.csv, final_validation_metrics.csv, od_strategy_comparison.csv oraz reports/final_report.md. Stan main: d9a2527.</small>
