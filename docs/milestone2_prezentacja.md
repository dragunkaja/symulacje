---
marp: true

paginate: true
backgroundColor: #ffffff
style: |
  section {
    font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
  }
---

# symulacja ruchu rowerowego w Krakowie
## postęp prac - wybór i formalizacja modelu
autorki: Julia Dorobis, Aleksandra Dousa, Kaja Dragun

---

## Cel i pytanie badawcze

![bg right:42%](grzegorzki.png)

- **Cel:** symulacja przejazdów rowerzystów na rzeczywistej sieci i porównanie z licznikami ZTP
- **Pytanie:** czy preferowanie infrastruktury rowerowej odtworzy natężenia lepiej niż wybór najkrótszej trasy?


---
![bg right:31%](output.png)

## Co zrobiliśmy

1. Wybraliśmy niewielki obszar Grzegórzek / ul. Kotlarskiej.
2. Pobraliśmy sieć rowerową z OpenStreetMap oraz infrastrukturę ZTP.
3. Przeanalizowaliśmy trzy artykuły dotyczące modelowania ruchu rowerowego.
4. Wybraliśmy prosty model agentowy z kolejką zdarzeń.
5. Przygotowaliśmy demonstracyjny prototyp wyznaczania tras i liczenia przejazdów na odcinkach.

---
Dane i napotkane problemy 

* dane z liczników - dzienny raport (przejazdy , pogoda)
* nie wiemy gdzie rowerzysci jechali (OD matrix)
  * proponowane rozwiazanie: (Cyclist Traffic Simulation and Analysis Tool)
    * centra o danej wadze 



---

# DES, ABM, hybrydowa — decyzja

| Podejście | Co daje? | Ograniczenie | Nasza decyzja |
|---|---|---|---|
| **DES** — zdarzenia | Prosta obsługa czasu przejazdu, szybki model | Sama kolejka nie określa wyboru trasy | **Mechanizm wykonania** |
| **ABM** — agenci | Każdy rowerzysta ma własne OD, trasę i prędkość | Wymaga założeń o popycie | **Logika modelu** |
| **ABM + DES** | Agenci + zdarzenia wejścia na kolejne odcinki | Bez dodatkowych reguł nie modeluje zatorów | **Wybór na alfa** |

implementacja: Python + NetworkX + heapq.


---

# algorytmy wykorzystywane w modelu 

| Etap | Algorytm | Rola |
|---|---|---|
| **1. Generowanie** | Losowanie ważone + stały `seed` | OD, czas startu, prędkość rowerzysty |
| **2A. Trasa bazowa** | **Dijkstra** z kosztem `L` | Najkrótsza odległość |
| **2B. Trasa rowerowa** | **Dijkstra** z kosztem `0,7 × L` dla `highway=cycleway` | Preferowanie wydzielonej drogi rowerowej |
| **3. Symulacja** | Kolejka priorytetowa `heapq` | Następne zdarzenie po czasie `Δt = L/v` |
| **4. Pomiar** | Zliczanie przejazdów po krawędziach | Natężenie w punktach liczników |