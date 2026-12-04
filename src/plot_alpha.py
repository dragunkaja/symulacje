"""Plot the network, active riders and counter totals from the same run."""

from collections import Counter

import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection
from matplotlib.colors import Normalize
from shapely.wkt import loads


def plot_results(graph, scenarios, window, output):
    positions = {node: (float(attrs["x"]), float(attrs["y"]))
                 for node, attrs in graph.nodes(data=True)}
    lines = {}
    for u, v, key, attrs in graph.edges(keys=True, data=True):
        points = tuple(loads(attrs["geometry"]).coords) if attrs.get("geometry") else (
            positions[u], positions[v])
        lines[u, v, key] = min(points, points[::-1])

    maps = []
    for _, result in scenarios:
        counts = Counter()
        for edge, count in result.edge_counts.items():
            counts[lines[edge]] += count
        maps.append(counts)
    scale = Normalize(0, max((max(counts.values(), default=0) for counts in maps), default=0) or 1)

    fig, axes = plt.subplots(2, 2, figsize=(12, 9), layout="constrained")
    timeline, counters = axes[1]
    fig.suptitle("Alfa DES · ruch rowerowy na Grzegórzkach", fontsize=17)
    start, end = window
    timeline.axvspan(0, (end - start) / 60, color="#e5edf6", label="Godzina pomiaru")
    colors = ("#245995", "#b45124")

    for index, ((label, result), counts) in enumerate(zip(scenarios, maps)):
        ax = axes[0, index]
        ax.add_collection(LineCollection(list(set(lines.values())), colors="#d0d5db", linewidths=0.7))
        heat = LineCollection(list(counts), cmap="viridis", norm=scale, linewidths=2)
        heat.set_array(list(counts.values()))
        ax.add_collection(heat)
        ax.autoscale()
        ax.set_aspect(1.56)  # Korekta proporcji długości i szerokości geograficznej Krakowa.
        ax.set_axis_off()
        ax.set_title(label)

        changes = Counter()
        for rider in result.cyclists:
            changes[rider.trip.start_second] += 1
            changes[rider.arrival_time] -= 1
        active = 0
        minutes, riders = [], []
        for second, change in sorted(changes.items()):
            active += change
            minutes.append((second - start) / 60)
            riders.append(active)
        timeline.step(minutes, riders, where="post", label=label, color=colors[index])

        ids = sorted(result.sensor_counts)
        positions_bar = [i + (index - 0.5) * 0.34 for i in range(len(ids))]
        bars = counters.bar(positions_bar, [result.sensor_counts[key] for key in ids],
                            width=0.34, label=label, color=colors[index])
        counters.bar_label(bars, padding=3)

    fig.colorbar(heat, ax=list(axes[0]), shrink=0.8, label="Przejazdy przez środek odcinka w godzinie")
    timeline.set(title="Przebieg symulacji", xlabel="Minuty od 08:00", ylabel="Agenci w trasie")
    timeline.legend(loc="upper left", fontsize=8)
    counters.set(title="Przejazdy przez liczniki w godzinie pomiaru", ylabel="Przejazdy")
    counters.set_xticks(range(len(ids)), [key.capitalize() for key in ids])
    counters.margins(y=0.17)
    counters.legend(fontsize=8)
    fig.savefig(output, dpi=160)
    plt.close(fig)
