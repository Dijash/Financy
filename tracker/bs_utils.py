import nepali_datetime

BS_MONTHS = [
    (1, 'Baishakh'),
    (2, 'Jestha'),
    (3, 'Ashadh'),
    (4, 'Shrawan'),
    (5, 'Bhadra'),
    (6, 'Ashwin'),
    (7, 'Kartik'),
    (8, 'Mangsir'),
    (9, 'Poush'),
    (10, 'Magh'),
    (11, 'Falgun'),
    (12, 'Chaitra'),
]

BS_MONTH_NAMES = dict(BS_MONTHS)


def get_today_bs():
    """Return today's date in Bikram Sambat."""
    return nepali_datetime.date.today()


def days_in_bs_month(bs_year, bs_month):
    """Return the number of days in the given BS year and month."""
    for day in range(32, 27, -1):
        try:
            nepali_datetime.date(bs_year, bs_month, day)
            return day
        except ValueError:
            continue
    return 30


def bs_to_ad(bs_year, bs_month, bs_day):
    """Convert a BS date to a Python datetime.date (AD), clamping bs_day to valid range."""
    max_day = days_in_bs_month(bs_year, bs_month)
    clamped_day = max(1, min(int(bs_day), max_day))
    return nepali_datetime.date(bs_year, bs_month, clamped_day).to_datetime_date()


def ad_to_bs(ad_date):
    """Convert a Python datetime.date (AD) to a nepali_datetime.date (BS)."""
    return nepali_datetime.date.from_datetime_date(ad_date)


def get_prev_next_bs_month(bs_year, bs_month):
    """Return ((prev_year, prev_month), (next_year, next_month)) for a BS month."""
    if bs_month == 1:
        prev_ym = (bs_year - 1, 12)
    else:
        prev_ym = (bs_year, bs_month - 1)

    if bs_month == 12:
        next_ym = (bs_year + 1, 1)
    else:
        next_ym = (bs_year, bs_month + 1)

    return prev_ym, next_ym


def build_bs_month_grid(bs_year, bs_month):
    """Build a 7-column SUN-SAT calendar matrix for the given BS month."""
    total_days = days_in_bs_month(bs_year, bs_month)
    first_ad = bs_to_ad(bs_year, bs_month, 1)
    today_ad = get_today_bs().to_datetime_date()

    # Python weekday(): Mon=0..Sat=5, Sun=6 -> Sunday-first column index 0..6
    start_col = (first_ad.weekday() + 1) % 7

    cells = [None] * start_col
    for bs_day in range(1, total_days + 1):
        ad_date = bs_to_ad(bs_year, bs_month, bs_day)
        cells.append({
            'bs_day': bs_day,
            'ad_date': ad_date,
            'ad_label': f'{ad_date:%b} {ad_date.day}',
            'bs_iso': f'{bs_year:04d}-{bs_month:02d}-{bs_day:02d}',
            'is_saturday': ad_date.weekday() == 5,
            'is_today': ad_date == today_ad,
        })

    while len(cells) % 7 != 0:
        cells.append(None)

    return [cells[i:i + 7] for i in range(0, len(cells), 7)]
