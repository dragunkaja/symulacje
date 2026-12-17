---
marp: true
theme: default
paginate: true
size: 16:9
lang: pl
style: |
  section {
    font-family: Arial, Helvetica, sans-serif;
    font-size: 26px;
    padding: 48px 65px;
    color: #263746;
  }
  h1 { color: #173a53; font-size: 1.45em; margin-bottom: 0.4em; }
  h2 { color: #087e79; font-size: 1.05em; }
  h3 { color: #173a53; font-size: 1em; margin: 0.5em 0 0.2em; }
  strong { color: #087e79; }
  table { font-size: 0.78em; }
  th { background: #e7f1f3; }
  blockquote {
    font-size: 0.58em;
    border: none;
    padding: 0;
    margin: 0.8em 0 0;
    color: #5b6b78;
  }
  section.title { text-align: center; justify-content: center; }
---

<!-- _class: title -->

# Symulacja ruchu rowerowego w Krakowie

## Model agentowy ABM + symulacja zdarzeń dyskretnych DES

**Cel:** analiza wpływu wyboru trasy na rozkład ruchu rowerowego.

Projekt obejmuje obszar Grzegórzek i sieć w rejonie ulicy Kotlarskiej.

---

![bg right:48% contain](./assets/animation.gif)

# 1. Co właściwie symulujemy?

Model odwzorowuje indywidualne podróże rowerzystów w rzeczywistej sieci drogowej.

- Graf sieci rowerowej: **614 węzłów i 1296 krawędzi**.
- Dane przestrzenne: OpenStreetMap i dane o infrastrukturze.
- Punkty porównania z pomiarami: liczniki na Kotlarskiej i Grzegórzeckiej.

### Dwa elementy modelu

- **ABM** – każdy rowerzysta jest osobnym agentem z własnym początkiem, celem i trasą.
- **DES** – kolejka zdarzeń obsługuje start, przejazd przez odcinki, minięcie licznika i dotarcie do celu.

> Animacja pokazuje ruch agentów w sieci. Nie jest to animacja końcowej walidacji.

---

# 2. Eksperyment demonstracyjny – założenia

Porównaliśmy dwie strategie wyznaczania tras:

| Strategia | Reguła |
|---|---|
| Najkrótsza | Minimalizacja długości trasy |
| Preferencja infrastruktury | 10% niższy koszt odcinków z infrastrukturą rowerową |

**Warunki eksperymentu:**

- 600 podróży rozpoczynanych w godzinie 8:00–9:00.
- 150 podróży w rozgrzewce 7:45–8:00.
- Ten sam syntetyczny popyt i ziarno losowe w obu wariantach.

---

![bg right:50% contain](./assets/comparison.png)

# 2. Eksperyment – wyniki

| Wynik | Najkrótsza | Preferencja |
|---|---:|---:|
| Kotlarska – przejazdy | 46 | 63 |
| Grzegórzecka – przejazdy | 136 | 170 |
| Średni czas podróży | 4,764 min | 4,779 min |

**180 z 750 agentów zmieniło trasę.** Wszystkie podróże zakończyły się poprawnie.

> Wyniki dotyczą syntetycznego eksperymentu, a nie walidacji. Mapowanie liczników jest prowizoryczne; przyjęto pomiar obu kierunków.

---

![bg right:50% contain](./assets/od_calibration.png)

# 3. Porównanie z pomiarami i kalibracja

### Kalibracja popytu

- Dane z lat **2023–2024** wykorzystano do dopasowania modelu.
- 6 stref daje 30 skierowanych par OD.
- Dwa liczniki nie pozwalają odtworzyć pełnej macierzy OD.
- Kalibrujemy jeden zagregowany udział grupy podróży.

Wybrany udział grupy OD: **75%**.

### Model całkowitego popytu

Model sezonowy osiągnął WAPE **12,93%**, podczas gdy prosty baseline 39,20%.

> Wykres kalibracji pokazuje dopasowanie zagregowanego udziału, a nie pełnej macierzy OD.

---

![bg right:50% contain](./assets/final_validation_2025.png)

# 4. Walidacja końcowa – 2025

Parametry dopasowano na danych z lat 2023–2024, a rok 2025 posłużył do walidacji czasowej.

- 30 realizacji symulacji dla każdego miesiąca.
- Porównanie średnich wyników DES z pomiarami obu liczników.

| Licznik | MAE | WAPE |
|---|---:|---:|
| Grzegórzecka | 13,71 | 12,03% |
| Kotlarska | 19,79 | 13,88% |
| Łącznie | 32,81 | **12,79%** |

> Walidacja dotyczy zagregowanych przejazdów w dwóch punktach pomiarowych, nie indywidualnych tras ani całej sieci.

---

# 5. Co dalej?

### Zrealizowano

- Przygotowanie i kontrolę danych oraz grafu.
- Implementację agentów i kolejki zdarzeń DES.
- Dwie strategie wyboru tras.
- Model sezonowego popytu i kalibrację zagregowanego OD.
- Walidację czasową na danych z 2025 roku.

---

# 5. Kolejne milestone'y

**M7 – Scenariusze infrastrukturalne**

- Przeniesienie scenariuszy do aktualnego silnika DES.
- Zamknięcie odcinka i dodanie lub poprawienie połączenia rowerowego.

**M8 – Porównanie scenariuszy**

- Te same warunki początkowe i kilka ziaren losowych.
- Analiza przepływów, czasów i długości tras.

**M9 – Podsumowanie**

- Wykresy, raport i wnioski.
- Ocena ograniczeń oraz odtwarzalność eksperymentów.

> Ograniczenia: dwa liczniki, syntetyczne źródła i cele podróży, brak korków, sygnalizacji i interakcji między rowerzystami.