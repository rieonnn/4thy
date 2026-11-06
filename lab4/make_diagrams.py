from matplotlib import pyplot as plt
from matplotlib.patches import Rectangle

OUT = '/mnt/data/lr4_solution'


def lifeline(ax, x, label, top=1.0, bottom=8.2):
    ax.text(
        x, top, label, ha='center', va='center', fontsize=15,
        bbox=dict(boxstyle='round,pad=0.5', fc='white', ec='black', lw=1.1),
    )
    ax.plot([x, x], [top + 0.48, bottom], color='black', lw=1.0, ls=(0, (4, 3)))


def msg(ax, x1, x2, y, label, dashed=False):
    ax.annotate(
        '', xy=(x2, y), xytext=(x1, y),
        arrowprops=dict(arrowstyle='-|>', lw=1.1, color='black',
                        linestyle='--' if dashed else '-'),
    )
    ax.text(
        (x1 + x2) / 2, y + 0.14, label, ha='center', va='bottom', fontsize=12.5,
        bbox=dict(fc='white', ec='none', alpha=0.92, pad=1.1),
    )


def self_msg(ax, x, y, label):
    ax.plot([x, x + 0.48, x + 0.48, x], [y, y, y - 0.46, y - 0.46], color='black', lw=1.1)
    ax.annotate('', xy=(x, y - 0.46), xytext=(x + 0.48, y - 0.46),
                arrowprops=dict(arrowstyle='-|>', lw=1.1))
    ax.text(x + 0.7, y - 0.23, label, ha='left', va='center', fontsize=12.5)


xs = [0.7, 3.0, 5.3, 7.6, 9.9, 12.2]
labels = ['Клиент', 'Сервис\nпоиска', 'PostgreSQL', 'Поставщик 1', 'Поставщик 2', 'Поставщик 3']

# Последовательный опрос
fig, ax = plt.subplots(figsize=(11, 6.2))
ax.set_xlim(-0.2, 13.0)
ax.set_ylim(9.0, 0)
ax.axis('off')
for x, label in zip(xs, labels):
    lifeline(ax, x, label)
msg(ax, xs[0], xs[1], 1.85, 'GET /search')
msg(ax, xs[1], xs[2], 2.65, 'SELECT рейсов за дату')
msg(ax, xs[2], xs[1], 3.10, 'Собственные рейсы', True)
msg(ax, xs[1], xs[3], 3.85, 'GET /flights?date')
msg(ax, xs[3], xs[1], 4.30, 'Рейсы / ошибка / тайм-аут', True)
msg(ax, xs[1], xs[4], 5.05, 'GET /flights?date')
msg(ax, xs[4], xs[1], 5.50, 'Рейсы / ошибка / тайм-аут', True)
msg(ax, xs[1], xs[5], 6.25, 'GET /flights?date')
msg(ax, xs[5], xs[1], 6.70, 'Рейсы / ошибка / тайм-аут', True)
self_msg(ax, xs[1], 7.35, 'build_routes, сортировка, top-20')
msg(ax, xs[1], xs[0], 8.35, 'JSON: маршруты, недоступные поставщики, время', True)
ax.text(6.4, 8.85, 'На каждого поставщика отводится до 2 с, включая один повтор через 200 мс.',
        ha='center', va='center', fontsize=10.5)
fig.tight_layout()
fig.savefig(f'{OUT}/uml_sequential.png', dpi=220, bbox_inches='tight')
plt.close(fig)

# Параллельный опрос с настоящим combined fragment par
fig, ax = plt.subplots(figsize=(11, 6.4))
ax.set_xlim(-0.2, 13.0)
ax.set_ylim(9.8, 0)
ax.axis('off')
for x, label in zip(xs, labels):
    lifeline(ax, x, label, bottom=9.1)
msg(ax, xs[0], xs[1], 1.85, 'GET /search')
left, right = 1.85, 12.75
top, bottom = 2.3, 7.35
ax.add_patch(Rectangle((left, top), right-left, bottom-top, fill=False, ec='black', lw=1.2))
ax.text(left + 0.18, top + 0.18, 'par', ha='left', va='top', fontsize=15, fontweight='bold',
        bbox=dict(fc='white', ec='none', pad=1.2))
for y in [3.56, 4.82, 6.08]:
    ax.plot([left, right], [y, y], color='black', lw=0.9, ls=(0, (3, 3)))
msg(ax, xs[1], xs[2], 2.83, 'SELECT рейсов')
msg(ax, xs[2], xs[1], 3.25, 'Собственные рейсы', True)
msg(ax, xs[1], xs[3], 4.08, 'GET /flights?date')
msg(ax, xs[3], xs[1], 4.53, 'Рейсы / ошибка / тайм-аут', True)
msg(ax, xs[1], xs[4], 5.34, 'GET /flights?date')
msg(ax, xs[4], xs[1], 5.78, 'Рейсы / ошибка / тайм-аут', True)
msg(ax, xs[1], xs[5], 6.58, 'GET /flights?date')
msg(ax, xs[5], xs[1], 7.02, 'Рейсы / ошибка / тайм-аут', True)
self_msg(ax, xs[1], 7.85, 'build_routes, сортировка, top-20')
msg(ax, xs[1], xs[0], 8.9, 'JSON: маршруты, недоступные поставщики, время', True)
ax.text(6.5, 9.55, 'Запросы к БД и трём поставщикам выполняются одновременно.',
        ha='center', va='center', fontsize=10.5)
fig.tight_layout()
fig.savefig(f'{OUT}/uml_parallel.png', dpi=220, bbox_inches='tight')
plt.close(fig)
