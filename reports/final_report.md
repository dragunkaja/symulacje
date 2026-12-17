# Raport końcowy — symulacja ruchu rowerowego

## Zakres

Model przewiduje bezwzględną średnią liczbę przejazdów na godzinę na licznikach
Kotlarska i Grzegórzecka. Model popytu uczono na latach 2023–2024. Rok 2025
pozostawiono wyłącznie do walidacji czasowej. Główny eksperyment dotyczy dni
roboczych o godzinie 8:00.

## Jakość danych

- wykonane kontrole: 18;
- zaliczone: 18;
- niezaliczone: 0.

Profile miesięczne są zgodne z danymi dziennymi, zawierają 24 godziny i nie
mają ujemnych wartości w okresie analitycznym. Punkty liczników są przypisane
do dwóch skierowanych krawędzi. Przyjęto założenie, że opublikowane natężenie
jest sumą obu kierunków.

## Model popytu

Model sezonowy jest średnią historyczną dla kombinacji miesiąc–typ dnia–godzina.
Baseline zna jedynie typ dnia i godzinę, ale ignoruje miesiąc.

| wariant | MAE | RMSE | WAPE | bias |
|---|---:|---:|---:|---:|
| seasonal | 33.17 | 41.22 | 12.93% | 6.42 |
| hourly_baseline | 100.58 | 113.16 | 39.20% | 6.42 |

## Kalibracja OD

- obserwowany udział Kotlarskiej w treningu: 0.591;
- wybrany zagregowany udział grupy OD: 0.675;
- średnia liczba przejazdów przez liczniki na jednego agenta: 0.1825.

Pełna macierz 30 par OD nie jest identyfikowalna przy dwóch licznikach. Wynik
należy interpretować jako kalibrację jednego zagregowanego scenariusza OD.
Tabela `sensitivity_analysis.csv` pokazuje zmianę przewidywanego udziału
Kotlarskiej dla wszystkich sprawdzonych wartości `od_share` od 0,40 do 0,75.

## Walidacja zintegrowanego modelu na 2025 roku

| sensor | MAE | RMSE | WAPE | bias |
|---|---:|---:|---:|---:|
| Grzegórzecka | 13.75 | 15.69 | 12.06% | -3.33 |
| Kotlarska | 23.91 | 32.29 | 16.77% | 14.86 |
| Total | 33.80 | 43.56 | 13.17% | 11.52 |

Przedziały predykcji wynikają z 30 realizacji z różnymi ziarnami. Parametry
modelu nie były ponownie dopasowywane do 2025 roku.

## Scenariusze infrastrukturalne

- `closure`: odcinek `595751041–595751044` — Najbardziej obciążony odcinek spoza liczników, którego usunięcie zachowuje silną spójność grafu.
- `improvement`: odcinek `311337241–3723590006` — Odcinek bez ZTP; koszt uogólniony zmniejszony do 0.70 długości.

| Scenariusz | Kotlarska | Grzegórzecka | czas [min] | zmienione trasy |
|---|---:|---:|---:|---:|
| baseline | 179.0 | 124.4 | 4.67 | 0.0% |
| closure | 179.0 | 124.4 | 4.89 | 35.6% |
| improvement | 179.0 | 124.4 | 4.68 | 17.8% |

Scenariusze są hipotetycznymi eksperymentami „co-jeśli”. Nie są prognozą
skutków zatwierdzonej inwestycji.

## Ograniczenia

- dostępne są tylko dwa liczniki, oba używane przy kalibracji struktury OD;
- nie wykonano niezależnej walidacji przestrzennej na trzecim liczniku;
- źródła i cele podróży są syntetyczne;
- model popytu odwzorowuje sezonowość historyczną, ale nie wykorzystuje pogody;
- sieć OSM i dane pomiarowe mogą reprezentować różne momenty w czasie;
- model nie zawiera korków, sygnalizacji ani interakcji między rowerzystami.

## Pliki wynikowe

- `calibration/results/processed/data_quality_report.csv`;
- `calibration/results/processed/demand_model_validation.csv`;
- `calibration/results/processed/od_share_calibration.csv`;
- `calibration/results/processed/final_validation.csv`;
- `calibration/results/processed/final_validation_metrics.csv`;
- `calibration/results/processed/sensitivity_analysis.csv`;
- `calibration/results/processed/scenario_results.csv`;
- `calibration/results/processed/scenario_summary.csv`;
- `reports/figures/demand_validation_2025.png`;
- `reports/figures/final_validation_2025.png`;
- `reports/figures/scenario_comparison.png`;
- `reports/figures/scenario_edges_map.png`.
