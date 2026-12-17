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
---

# Symulacja ruchu rowerowego na Grzegórzkach

## Postępy: model alfa ABM + DES

**Cel:** symulowanie indywidualnych podróży na rzeczywistej sieci i badanie wpływu sposobu wyboru tras na natężenie ruchu.

- Graf OSM wzbogacony danymi ZTP: **614 węzłów, 1296 skierowanych krawędzi** po filtracji.
- Dwa modelowane liczniki: **Kotlarska i Grzegórzecka**.
- Gotowe: działająca symulacja, dwa warianty trasowania, wykresy i weryfikacja kodu.

---

# Wybrana metoda: ABM + DES

**ABM (model agentowy)**
- Każdy rowerzysta ma własny początek i cel, czas startu, prędkość oraz trasę.
- Agent zmienia stan: `waiting → riding → arrived`.

**DES (symulacja zdarzeniowa)**
- Jedna kolejka priorytetowa `heapq` obsługuje zdarzenia w kolejności czasu:

  `DEPARTURE → EDGE_ENTRY → SENSOR_CROSSING → EDGE_EXIT → ARRIVAL`

- Czas przejazdu odcinka = **długość / prędkość rowerzysty**.

<small>Model nie uwzględnia jeszcze wzajemnego blokowania się rowerzystów, korków ani sygnalizacji.</small>

---

# Scenariusz eksperymentu i algorytmy

- **1200** podróży rozpoczynanych między **8:00 a 9:00**.
- **300** dodatkowych podróży w rozgrzewce **7:45–8:00** — razem **1500 agentów**.
- Te same podróże i losowania porównujemy w dwóch wariantach algorytmu **Dijkstry**:

| Strategia | Koszt odcinka |
|---|---|
| `shortest` | Długość odcinka |
| `infrastructure_preferred` | `0,90 × długość` dla preferowanej infrastruktury rowerowej; inaczej długość |

**Ważne:** mnożnik `0,90` zmienia **wybór trasy**, a nie jej rzeczywistą długość czy czas przejazdu.

---

# Rozkład ruchu na grafie

![width:1160px](img/mapy_ruchu.png)

<small>Kolor odcinka oznacza liczbę symulowanych przejazdów w godzinie 8:00–9:00.</small>

---

# Ruch w czasie

![bg right:46% contain](img/aktywni_rowerzysci.png)

- Wykres przedstawia **liczbę agentów będących aktualnie w podróży**
- Przed 8:00 liczba aktywnych rowerzystów rośnie dzięki rozgrzewce
- Między 8:00 a 9:00 agenci **rozpoczynają i kończą** podróże
- Po 9:00 kończą się ostatnie przejazdy, ale nie zaczynają się nowe

<small>Wykres aktywnych podróży</small>

---

# Wyniki porównania tras

![bg right:48% contain](img/przejazdy_liczniki.png)

| Licznik | Najkrótsza | Preferencja |
|---|---:|---:|
| Kotlarska | 83 | 118 |
| Grzegórzecka | 273 | 332 |

- **369 z 1500** agentów (24,6%) zmieniło trasę.
- Średni czas podróży: **4,834 min** vs **4,849 min**.

<small>Zmiana kosztu tras wpłynęła na przepływy ale nie dowodzi jeszcze, która strategia lepiej opisuje rzeczywisty ruch.</small>

---

# Weryfikacja, ograniczenia i następny krok

**Co działa:**
- Wszystkie **1500 podróży** zakończono w obu wariantach.
- Weryfikacja przebiegu tras i zdarzeń udana
- Wyniki zapisują przejazdy po odcinkach i przez liczniki.

**Co pozostaje:**
- Obecna alfa używa **równomiernego popytu między parami OD**, a nie wcześniej skalibrowanego udziału 60%.
- Lokalizacje liczników i liczenie obu kierunków są **założeniami roboczymi**.
- **Następny krok:** ponowna kalibracja OD na nowym silniku i porównanie z pomiarami z października oraz walidacją z listopada.
