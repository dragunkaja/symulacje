# Raport końcowy — symulacja ruchu rowerowego

## Zakres i implementacja

Model popytu uczono na latach 2023–2024, a rok 2025 pozostawiono do walidacji
czasowej. Kalibracja i walidacja używają `src/simulator.py`, grafu wczytanego z
`bicycle_only=True` oraz `configs/sensor_map.csv`. Okno pomiarowe ma postać
`[08:00,09:00)`, a rozgrzewka trwa 15 minut.

## Jakość danych

- wykonane kontrole: 20;
- zaliczone: 20;
- niezaliczone: 0.

Wartości liczników są traktowane jako suma obu kierunków.

## Model całkowitego popytu

Model sezonowy jest średnią historyczną dla kombinacji miesiąc–typ dnia–godzina.
Baseline zna jedynie typ dnia i godzinę.

| wariant | MAE | RMSE | WAPE | bias |
|---|---:|---:|---:|---:|
| seasonal | 33.17 | 41.22 | 12.93% | 6.42 |
| hourly_baseline | 100.58 | 113.16 | 39.20% | 6.42 |

## Kalibracja OD

- obserwowany udział Kotlarskiej w treningu: 0.591;
- wybrany zagregowany udział grupy OD: 0.750;
- przejazdy przez liczniki na jednego agenta: 0.2029.

Pełna macierz 30 par OD ma rząd 2 i nie jest identyfikowalna przy dwóch
licznikach. Kalibrowany jest tylko jeden zagregowany udział grupy OD.

## Walidacja na 2025 roku

| sensor | MAE | RMSE | WAPE | bias |
|---|---:|---:|---:|---:|
| Grzegórzecka | 13.71 | 15.69 | 12.03% | -0.39 |
| Kotlarska | 19.79 | 26.24 | 13.88% | 5.73 |
| Total | 32.81 | 40.24 | 12.79% | 5.33 |

Wykorzystano 30 realizacji dla każdego miesiąca. Parametry
nie były ponownie dopasowywane do 2025 roku.

## Scenariusze infrastrukturalne

Nie są uruchamiane w tym pipeline. Dotychczasowe pliki scenariuszy pochodzą ze
starszego silnika i są wynikami historycznymi. Wymagają osobnej migracji do DES.

## Ograniczenia

- dostępne są tylko dwa liczniki;
- brak niezależnej walidacji przestrzennej na trzecim liczniku;
- źródła i cele podróży są syntetyczne;
- model popytu nie wykorzystuje pogody;
- model nie zawiera korków, sygnalizacji ani interakcji między rowerzystami.
