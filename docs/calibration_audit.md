# Audyt P0 modelu ruchu rowerowego

## Ustalenia i decyzje

| Priorytet | Miejsce | Ustalenie | Wpływ i decyzja |
|---|---|---|---|
| P0 | `grzegorzki_bike_network_project/src/validate_graph.py` | Potwierdzony błąd typu. CSV używa tekstu, graf OSMnx ma identyfikatory liczbowe. | Walidator odszukuje pełny klucz krawędzi i używa oryginalnych identyfikatorów grafu. Zgłasza brak krawędzi zamiast zapisywać fałszywy brak połączenia. |
| P0 | `calibration/src/prepare_calibration_data.py` | Historyczny raport przyznaje `confirmed` według listy zapisanej w kodzie. Współrzędne z dwóch plików wskazują różne odcinki. | Nowe mapowanie ma status `provisional`. Wyniki starszego pipeline'u są punktem odniesienia. |
| P0 | `src/model_alpha.py` | Największa silnie spójna składowa pomija część wlotów, wylotów i rejon 50 w generatorze OD. Model obecnie przepuszcza krawędzie z `access=no`. | Mały graf ZTP pozostaje odniesieniem. Użycie składowej to jawne ograniczenie zasięgu symulacji. Audyt testuje wpływ odfiltrowania `access=no`. |
| P1 | `src/model_alpha.py` | Pomiar odbywa się w połowie krawędzi i wszystkie starty są wewnątrz okna. Kryterium OSM premiuje tylko `highway=cycleway`. | Po zatwierdzeniu P0 można użyć przekrojów, rozbiegu i wspólnej klasyfikacji kosztu oraz dostępności. |
| P1 | `calibration/src/calibrate_parameters.py` | Listopad jest odłożony. Walidacja testuje przeniesienie stałego popytu do miesiąca o niższym mierzonym ruchu. | Wniosek o skuteczności trasowania trzeba oddzielić od zmiany natężenia. Dwa liczniki ograniczają identyfikowalność OD. |

## Graf referencyjny

| Zapisany graf | Węzły / krawędzie | Słabe / silne składowe | Największa silna składowa | Odcinki z `access=no` / `bicycle=no` | Pokrycie |
|---|---:|---:|---:|---:|---|
| Mały surowy OSM | 796 / 1660 | 19 / 65 | 665 / 1459 | 89 / 0 | Dwa liczniki i ich podstawowe pary kierunkowe |
| Mały wzbogacony ZTP | 796 / 1660 | 19 / 65 | 665 / 1459 | 89 / 0 | Oba warianty dwóch liczników, wszystkie wybrane krawędzie w największej silnej składowej |
| Większy surowy OSM | 3327 / 6562 | 35 / 86 | 3172 / 6355 | 272 / 0 | Dwa podstawowe przekroje występują w największej silnej składowej |
| Większy przetworzony | 4981 / 9622 | 94 / 177 | 4514 / 8939 | 5 / 0 | Sześć liczników z kandydatami. Wszystkie 30 uporządkowanych par różnych liczników ma skierowaną ścieżkę między kandydatami |

`network.graphml` i większy `data/raw/network_existing.graphml` są identyczne bajtowo. Dla większego przetworzonego grafu odległości kandydatów wynoszą 0,18–30,14 m. W szczególności Kopernika przekracza próg ostrzeżenia 30 m. Macierz bada osiągalność topologiczną od końca pierwszej krawędzi do początku drugiej. Nie potwierdza fizycznego położenia urządzeń ani dostępności każdej trasy dla roweru.

Punktem odniesienia jest `data/processed/osm_kotlarska_ztp.graphml` o SHA-256 `8c2fcc7740a97b704ed66456fb653168d07ce74367b0092c3b6e906810afdcc8`. Zachowuje zakres dotychczasowej kalibracji, oba liczniki i atrybuty ZTP. Większy obszar wprowadziłby kolejne prowizoryczne przypisania i zmienił zakres OD.

W małym grafie 221 skierowanych krawędzi z `oneway=True` nie ma połączenia odwrotnego między tymi samymi węzłami. Trzy mają połączenie odwrotne, co samo w sobie nie dowodzi błędu, bo może to być inna krawędź równoległa. Wszystkie wybrane przekroje mają jawne krawędzie w obu kierunkach z `oneway=False`.

Po ograniczeniu małego grafu do największej silnej składowej ubywa 131 węzłów i 201 krawędzi. Wśród nich jest 8 przejść do składowej i 11 wyjść. Dotyczy to m.in. wlotów i wylotów na ciągach Kotlarska–Most Kotlarski, Aleja Pokoju i Aleja Powstania Warszawskiego. Rejon 50 ma 26 węzłów w pełnym grafie i znika z listy stref kwalifikujących się do OD po zastosowaniu progu 10 węzłów. Wyniki opisują ruch generowany wewnątrz wybranego obszaru. Dane w repozytorium nie określają wielkości potoków traconych na granicy.

W małym grafie 89 krawędzi ma `access=no` bez jawnego wyjątku w tagu `bicycle`. Z tego 79 leży wewnątrz używanej składowej. Kontrolne wyłączenie wszystkich 89 krawędzi i ponowny wybór silnej składowej dały 647 węzłów, 1378 krawędzi i te same sześć kwalifikujących się stref. Żadna z ośmiu wybranych krawędzi liczników nie ma tego tagu. Zerowa liczba `bicycle=no` oznacza brak tak zapisanego zakazu w pliku. Filtracja tras pozostaje pracą P1.

## Wybór przekrojów i kierunki

| Licznik | Różnica między punktami | Podstawowy odcinek z metadanych | Alternatywny odcinek z drugiego pliku |
|---|---:|---|---|
| Kotlarska | 39,23 m | 0,04 m od `path`, 93,87% pokrycia ZTP | 2,89 m od innego `path`, 100% pokrycia ZTP |
| Grzegórzecka | 74,09 m | 0,28 m od `cycleway`, 100% pokrycia ZTP | 20,01 m od ul. Rzeźniczej, `residential`, 0% pokrycia ZTP |

Metadane dają spójne geometrycznie i infrastrukturalnie przypisanie obu liczników. Pokrycie ZTP opisuje odcinek, a opis i współrzędne nie przesądzają o instalacji fizycznej. Dla alternatywnej Grzegórzeckiej w promieniu 30 m są także kandydaci typu `cycleway` z pokryciem ZTP. Rzeźnicza pozostaje wariantem odtwarzającym najbliższy odcinek z drugiego źródła i ma niską pewność. Wybór nie korzystał z natężeń ani błędów dopasowania.

W `configs/sensor_map.csv` każda para licznik–źródło opisuje jeden przekrój. `fraction` to udział długości geometrii liczony od węzła `u` po rzutowaniu w EPSG:2180. `forward` i `reverse` oznaczają przeciwne krawędzie tego przekroju. Kierunki jazdy rejestrowane przez urządzenie są nieznane. Roboczy wariant `both` oznacza użycie dwóch wierszy z tego samego źródła dla licznika. Wariant jednokierunkowy używa jednego wiersza. Źródła współrzędnych są alternatywne. Walidator odrzuca zduplikowany kierunek, nieistniejącą krawędź i niespójny ułamek w parze odwrotnej. Zliczanie zdarzeń i reguły dotyczące powtórnego przekroczenia należą do P1.

Kontrola wrażliwości na jednym archiwalnym przebiegu `results/alpha_shortest.csv` pokazuje skalę różnic. Są to sumy z krawędzi, z historycznym pomiarem w środku odcinka. Brak wiersza krawędzi w tym CSV oznacza zero zliczeń w przebiegu.

| Źródło lokalizacji | Licznik | Tylko forward | Tylko reverse | Oba kierunki |
|---|---|---:|---:|---:|
| Metadane | Kotlarska | 17 | 29 | 46 |
| Metadane | Grzegórzecka | 27 | 114 | 141 |
| Współrzędne alternatywne | Kotlarska | 1 | 0 | 1 |
| Współrzędne alternatywne | Grzegórzecka | 93 | 94 | 187 |

Ta kontrola ilustruje wrażliwość modelu na założenia. Nie identyfikuje fizycznego kierunku pomiaru ani nie wybiera lokalizacji według dopasowania.

## Odtworzenie

Z katalogu głównego repozytorium, z aktywnego środowiska zawierającego używane biblioteki:

```bash
python calibration/src/audit_sensor_map.py
python -m grzegorzki_bike_network_project.src.validate_graph --output-dir calibration/results/p0
python -m unittest discover -s tests -v
```

W `calibration/results/p0` znajdują się statyczna mapa PNG, tabela kandydatów w promieniu 30 m oraz naprawiona macierz osiągalności. Jeśli w zadanym promieniu nie ma krawędzi, skrypt zachowuje najbliższego kandydata. Skrypt wypisuje pełne hashe grafu i konfiguracji. SHA-256 obecnego mapowania to `aa71b9a9bdc440903e94c3c5faddbc3157ec64354de6a621739102b66354b33f`.
