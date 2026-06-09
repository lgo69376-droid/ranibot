import sqlite3
import json
import random
from datetime import datetime


class Database:
    def __init__(self):
        self.conn = sqlite3.connect('economy.db', check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.create_tables()

    def create_tables(self):
        c = self.conn.cursor()
        c.executescript('''
            CREATE TABLE IF NOT EXISTS users (
                user_id     INTEGER,
                guild_id    INTEGER,
                balance     INTEGER DEFAULT 1000,
                bank        INTEGER DEFAULT 0,
                bank_limit  INTEGER DEFAULT 10000,
                xp          INTEGER DEFAULT 0,
                level       INTEGER DEFAULT 1,
                inventory   TEXT    DEFAULT '{}',
                prison_until REAL   DEFAULT 0,
                loan        INTEGER DEFAULT 0,
                loan_rate   REAL    DEFAULT 0,
                PRIMARY KEY (user_id, guild_id)
            );
            CREATE TABLE IF NOT EXISTS cooldowns (
                user_id   INTEGER,
                guild_id  INTEGER,
                action    TEXT,
                last_used REAL,
                PRIMARY KEY (user_id, guild_id, action)
            );
            CREATE TABLE IF NOT EXISTS stocks (
                symbol TEXT PRIMARY KEY,
                name   TEXT,
                price  REAL,
                change REAL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS user_stocks (
                user_id   INTEGER,
                symbol    TEXT,
                amount    INTEGER DEFAULT 0,
                avg_price REAL    DEFAULT 0,
                PRIMARY KEY (user_id, symbol)
            );
            CREATE TABLE IF NOT EXISTS shop_items (
                item_id     TEXT PRIMARY KEY,
                name        TEXT,
                description TEXT,
                price       INTEGER,
                category    TEXT,
                effect      TEXT DEFAULT '{}'
            );
            CREATE TABLE IF NOT EXISTS lottery (
                guild_id   INTEGER,
                user_id    INTEGER,
                tickets    INTEGER DEFAULT 0,
                PRIMARY KEY (guild_id, user_id)
            );
            CREATE TABLE IF NOT EXISTS lottery_pot (
                guild_id INTEGER PRIMARY KEY,
                pot      INTEGER DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS achievements (
                user_id  INTEGER,
                guild_id INTEGER,
                ach_id   TEXT,
                PRIMARY KEY (user_id, guild_id, ach_id)
            );
            CREATE TABLE IF NOT EXISTS gorani (
                user_id  INTEGER,
                guild_id INTEGER,
                grade    TEXT,
                count    INTEGER DEFAULT 0,
                PRIMARY KEY (user_id, guild_id, grade)
            );
        ''')

        shop = [
            ('fishing_rod',  '낚싯대',        '낚시 수익 1.5배',         5000,  'tool',    '{"fishing_mult": 1.5}'),
            ('pickaxe',      '곡괭이',         '채굴 수익 1.5배',         7000,  'tool',    '{"mining_mult": 1.5}'),
            ('lucky_charm',  '행운의 부적',    '도박 당첨 확률 +5%',      10000, 'special', '{"luck": 0.05}'),
            ('safe',         '금고',           '은행 한도 2배',           15000, 'upgrade', '{"bank_mult": 2}'),
            ('getaway_car',  '도주 차량',      '범죄/강도 성공률 +30%',   8000,  'tool',    '{"crime_mult": 1.3}'),
            ('lockpick',     '자물쇠 해제기',  '탈옥 성공률 +50%',        3000,  'tool',    '{"escape_mult": 1.5}'),
            ('vip_pass',     'VIP 패스',       '모든 쿨타임 20% 감소',    20000, 'special', '{"cd_reduce": 0.2}'),
        ]
        c.executemany(
            'INSERT OR IGNORE INTO shop_items VALUES (?,?,?,?,?,?)', shop
        )

        stocks = [
            ('COIN',  '코인코퍼레이션', 1000.0, 0),
            ('GAMER', '게이머스',       500.0,  0),
            ('FOOD',  '푸드체인',       250.0,  0),
            ('TECH',  '테크스타',       2000.0, 0),
            ('SCAM',  '스캠코인',       100.0,  0),
        ]
        c.executemany(
            'INSERT OR IGNORE INTO stocks VALUES (?,?,?,?)', stocks
        )

        self.conn.commit()
        self._migrate()

    def _migrate(self):
        """기존 users 테이블에 신규 컬럼을 안전하게 추가."""
        cols = [r[1] for r in self.conn.execute('PRAGMA table_info(users)')]
        new_cols = {
            'daily_streak':  'INTEGER DEFAULT 0',
            'last_daily':    'TEXT    DEFAULT ""',
            'total_wagered': 'INTEGER DEFAULT 0',
            'total_won':     'INTEGER DEFAULT 0',
            'games_played':  'INTEGER DEFAULT 0',
            'games_won':     'INTEGER DEFAULT 0',
            'biggest_win':   'INTEGER DEFAULT 0',
        }
        for col, ddl in new_cols.items():
            if col not in cols:
                self.conn.execute(f'ALTER TABLE users ADD COLUMN {col} {ddl}')
        self.conn.commit()

    # ── user ──────────────────────────────────────────────────────────────
    def get_user(self, uid, gid):
        """가입한 유저면 dict, 아니면 None 을 반환합니다 (자동 생성하지 않음)."""
        c = self.conn.cursor()
        c.execute('SELECT * FROM users WHERE user_id=? AND guild_id=?', (uid, gid))
        row = c.fetchone()
        return dict(row) if row else None

    def is_registered(self, uid, gid):
        c = self.conn.cursor()
        c.execute('SELECT 1 FROM users WHERE user_id=? AND guild_id=?', (uid, gid))
        return c.fetchone() is not None

    def register(self, uid, gid, starting=50000):
        """가입 처리 후 시작 자금을 지급합니다. 이미 가입했으면 False."""
        if self.is_registered(uid, gid):
            return False
        self.conn.execute(
            'INSERT INTO users (user_id, guild_id, balance) VALUES (?,?,?)',
            (uid, gid, starting)
        )
        self.conn.commit()
        return True

    def update_balance(self, uid, gid, amount):
        self.conn.execute(
            'UPDATE users SET balance=balance+? WHERE user_id=? AND guild_id=?',
            (amount, uid, gid)
        )
        self.conn.commit()

    def set_balance(self, uid, gid, amount):
        """잔액을 정확히 amount 로 설정 (관리자용)."""
        self.conn.execute(
            'UPDATE users SET balance=? WHERE user_id=? AND guild_id=?',
            (amount, uid, gid)
        )
        self.conn.commit()

    def loss_penalty(self, uid, gid, bet):
        """도박 패배 시 베팅액의 추가 0.5배를 차감해 총 손실을 1.5배로 만든다.
        (베팅액은 게임 시작 때 이미 차감되어 있으므로 여기서는 0.5배만 추가 차감)
        차감한 페널티 금액을 반환. 잔액은 마이너스가 될 수 있다(빚)."""
        penalty = bet // 2
        if penalty > 0:
            self.update_balance(uid, gid, -penalty)
        return penalty

    def move_to_bank(self, uid, gid, amount):
        self.conn.execute(
            'UPDATE users SET balance=balance-?, bank=bank+? WHERE user_id=? AND guild_id=?',
            (amount, amount, uid, gid)
        )
        self.conn.commit()

    def move_from_bank(self, uid, gid, amount):
        self.conn.execute(
            'UPDATE users SET bank=bank-?, balance=balance+? WHERE user_id=? AND guild_id=?',
            (amount, amount, uid, gid)
        )
        self.conn.commit()

    def add_xp(self, uid, gid):
        if not self.is_registered(uid, gid):
            return None, None
        gain = random.randint(5, 15)
        self.conn.execute(
            'UPDATE users SET xp=xp+? WHERE user_id=? AND guild_id=?',
            (gain, uid, gid)
        )
        self.conn.commit()
        user = self.get_user(uid, gid)
        needed = user['level'] * 100
        if user['xp'] >= needed:
            reward = user['level'] * 500
            self.conn.execute(
                'UPDATE users SET level=level+1, xp=0, balance=balance+? WHERE user_id=? AND guild_id=?',
                (reward, uid, gid)
            )
            self.conn.commit()
            return user['level'] + 1, reward
        return None, None

    def get_leaderboard(self, gid, limit=10):
        c = self.conn.cursor()
        c.execute(
            'SELECT user_id, balance+bank AS total FROM users WHERE guild_id=? ORDER BY total DESC LIMIT ?',
            (gid, limit)
        )
        return [dict(r) for r in c.fetchall()]

    # ── cooldown ──────────────────────────────────────────────────────────
    def get_cooldown(self, uid, gid, action):
        c = self.conn.cursor()
        c.execute(
            'SELECT last_used FROM cooldowns WHERE user_id=? AND guild_id=? AND action=?',
            (uid, gid, action)
        )
        row = c.fetchone()
        return row['last_used'] if row else 0

    def set_cooldown(self, uid, gid, action):
        self.conn.execute(
            'INSERT OR REPLACE INTO cooldowns VALUES (?,?,?,?)',
            (uid, gid, action, datetime.now().timestamp())
        )
        self.conn.commit()

    def remaining_cd(self, uid, gid, action, base_seconds, inv):
        cd = int(base_seconds * (0.8 if 'vip_pass' in inv else 1.0))
        elapsed = datetime.now().timestamp() - self.get_cooldown(uid, gid, action)
        left = cd - elapsed
        if left <= 0:
            return None
        h, m, s = int(left // 3600), int((left % 3600) // 60), int(left % 60)
        return f'{h}시간 {m}분 {s}초' if h else (f'{m}분 {s}초' if m else f'{s}초')

    # ── inventory ─────────────────────────────────────────────────────────
    def get_inv(self, uid, gid):
        return json.loads(self.get_user(uid, gid)['inventory'])

    def _save_inv(self, uid, gid, inv):
        self.conn.execute(
            'UPDATE users SET inventory=? WHERE user_id=? AND guild_id=?',
            (json.dumps(inv), uid, gid)
        )
        self.conn.commit()

    def add_item(self, uid, gid, item_id, qty=1):
        inv = self.get_inv(uid, gid)
        inv[item_id] = inv.get(item_id, 0) + qty
        self._save_inv(uid, gid, inv)

    def remove_item(self, uid, gid, item_id, qty=1):
        inv = self.get_inv(uid, gid)
        if inv.get(item_id, 0) < qty:
            return False
        inv[item_id] -= qty
        if inv[item_id] <= 0:
            del inv[item_id]
        self._save_inv(uid, gid, inv)
        return True

    def set_item(self, uid, gid, item_id, count):
        """아이템 개수를 정확히 count 로 설정 (0 이하면 제거, 관리자용)."""
        inv = self.get_inv(uid, gid)
        if count <= 0:
            inv.pop(item_id, None)
        else:
            inv[item_id] = count
        self._save_inv(uid, gid, inv)

    # ── shop ──────────────────────────────────────────────────────────────
    def get_shop(self):
        return [dict(r) for r in self.conn.execute('SELECT * FROM shop_items').fetchall()]

    def get_shop_item(self, item_id):
        c = self.conn.cursor()
        c.execute('SELECT * FROM shop_items WHERE item_id=?', (item_id,))
        row = c.fetchone()
        return dict(row) if row else None

    # ── prison ────────────────────────────────────────────────────────────
    def set_prison(self, uid, gid, until_ts):
        self.conn.execute(
            'UPDATE users SET prison_until=? WHERE user_id=? AND guild_id=?',
            (until_ts, uid, gid)
        )
        self.conn.commit()

    def in_prison(self, uid, gid):
        user = self.get_user(uid, gid)
        left = user['prison_until'] - datetime.now().timestamp()
        if left <= 0:
            return None
        m, s = int(left // 60), int(left % 60)
        return f'{m}분 {s}초'

    # ── loan ──────────────────────────────────────────────────────────────
    def set_loan(self, uid, gid, amount, rate):
        self.conn.execute(
            'UPDATE users SET loan=?, loan_rate=? WHERE user_id=? AND guild_id=?',
            (amount, rate, uid, gid)
        )
        self.conn.commit()

    # ── stocks ────────────────────────────────────────────────────────────
    def get_stocks(self):
        return [dict(r) for r in self.conn.execute('SELECT * FROM stocks').fetchall()]

    def get_stock(self, symbol):
        c = self.conn.cursor()
        c.execute('SELECT * FROM stocks WHERE symbol=?', (symbol.upper(),))
        row = c.fetchone()
        return dict(row) if row else None

    def update_stock_price(self, symbol, price, change):
        self.conn.execute(
            'UPDATE stocks SET price=?, change=? WHERE symbol=?',
            (price, change, symbol)
        )
        self.conn.commit()

    def get_user_stocks(self, uid):
        return [dict(r) for r in
                self.conn.execute('SELECT * FROM user_stocks WHERE user_id=?', (uid,)).fetchall()]

    def buy_stock(self, uid, symbol, qty, price):
        c = self.conn.cursor()
        c.execute('SELECT * FROM user_stocks WHERE user_id=? AND symbol=?', (uid, symbol))
        row = c.fetchone()
        if row:
            row = dict(row)
            new_qty = row['amount'] + qty
            new_avg = (row['avg_price'] * row['amount'] + price * qty) / new_qty
            self.conn.execute(
                'UPDATE user_stocks SET amount=?, avg_price=? WHERE user_id=? AND symbol=?',
                (new_qty, new_avg, uid, symbol)
            )
        else:
            self.conn.execute(
                'INSERT INTO user_stocks VALUES (?,?,?,?)',
                (uid, symbol, qty, price)
            )
        self.conn.commit()

    def sell_stock(self, uid, symbol, qty):
        c = self.conn.cursor()
        c.execute('SELECT * FROM user_stocks WHERE user_id=? AND symbol=?', (uid, symbol))
        row = c.fetchone()
        if not row or dict(row)['amount'] < qty:
            return False
        new_qty = dict(row)['amount'] - qty
        if new_qty == 0:
            self.conn.execute(
                'DELETE FROM user_stocks WHERE user_id=? AND symbol=?', (uid, symbol)
            )
        else:
            self.conn.execute(
                'UPDATE user_stocks SET amount=? WHERE user_id=? AND symbol=?',
                (new_qty, uid, symbol)
            )
        self.conn.commit()
        return True

    # ── 도박 통계 ─────────────────────────────────────────────────────────
    def record_gamble(self, uid, gid, bet, won, payout=0):
        """도박 1회 결과를 통계에 기록. payout=총 받은 금액(베팅 포함)."""
        self.conn.execute(
            '''UPDATE users SET
                 total_wagered = total_wagered + ?,
                 games_played  = games_played + 1,
                 games_won     = games_won + ?,
                 total_won     = total_won + ?,
                 biggest_win   = MAX(biggest_win, ?)
               WHERE user_id=? AND guild_id=?''',
            (bet, 1 if won else 0, payout if won else 0,
             payout - bet if won else 0, uid, gid)
        )
        self.conn.commit()

    # ── 출석 스트릭 ───────────────────────────────────────────────────────
    def update_streak(self, uid, gid):
        """출석 스트릭을 갱신하고 (스트릭 일수)를 반환. 하루 차이면 +1, 그 이상이면 1로 리셋."""
        from datetime import date, timedelta
        u = self.get_user(uid, gid)
        today = date.today().isoformat()
        last = u['last_daily']
        if last == today:
            return u['daily_streak']               # 이미 오늘 출석
        yesterday = (date.today() - timedelta(days=1)).isoformat()
        streak = u['daily_streak'] + 1 if last == yesterday else 1
        self.conn.execute(
            'UPDATE users SET daily_streak=?, last_daily=? WHERE user_id=? AND guild_id=?',
            (streak, today, uid, gid)
        )
        self.conn.commit()
        return streak

    # ── 복권 ──────────────────────────────────────────────────────────────
    def buy_tickets(self, uid, gid, count, cost):
        self.conn.execute(
            'INSERT INTO lottery (guild_id, user_id, tickets) VALUES (?,?,?) '
            'ON CONFLICT(guild_id, user_id) DO UPDATE SET tickets=tickets+?',
            (gid, uid, count, count)
        )
        self.conn.execute(
            'INSERT INTO lottery_pot (guild_id, pot) VALUES (?,?) '
            'ON CONFLICT(guild_id) DO UPDATE SET pot=pot+?',
            (gid, cost, cost)
        )
        self.conn.commit()

    def get_tickets(self, uid, gid):
        c = self.conn.cursor()
        c.execute('SELECT tickets FROM lottery WHERE guild_id=? AND user_id=?', (gid, uid))
        row = c.fetchone()
        return row['tickets'] if row else 0

    def get_lottery_pot(self, gid):
        c = self.conn.cursor()
        c.execute('SELECT pot FROM lottery_pot WHERE guild_id=?', (gid,))
        row = c.fetchone()
        return row['pot'] if row else 0

    def get_lottery_entries(self, gid):
        """[(user_id, tickets), ...] 반환."""
        return [(r['user_id'], r['tickets']) for r in
                self.conn.execute('SELECT user_id, tickets FROM lottery WHERE guild_id=? AND tickets>0', (gid,)).fetchall()]

    def reset_lottery(self, gid):
        self.conn.execute('DELETE FROM lottery WHERE guild_id=?', (gid,))
        self.conn.execute('UPDATE lottery_pot SET pot=0 WHERE guild_id=?', (gid,))
        self.conn.commit()

    # ── 업적 ──────────────────────────────────────────────────────────────
    def has_achievement(self, uid, gid, ach_id):
        c = self.conn.cursor()
        c.execute('SELECT 1 FROM achievements WHERE user_id=? AND guild_id=? AND ach_id=?',
                  (uid, gid, ach_id))
        return c.fetchone() is not None

    def grant_achievement(self, uid, gid, ach_id):
        """업적 부여. 새로 부여되면 True, 이미 있으면 False."""
        if self.has_achievement(uid, gid, ach_id):
            return False
        self.conn.execute('INSERT INTO achievements VALUES (?,?,?)', (uid, gid, ach_id))
        self.conn.commit()
        return True

    def get_achievements(self, uid, gid):
        return [r['ach_id'] for r in
                self.conn.execute('SELECT ach_id FROM achievements WHERE user_id=? AND guild_id=?',
                                  (uid, gid)).fetchall()]

    # ── 고라니 수집 ───────────────────────────────────────────────────────
    def add_gorani(self, uid, gid, grade):
        self.conn.execute(
            'INSERT INTO gorani (user_id, guild_id, grade, count) VALUES (?,?,?,1) '
            'ON CONFLICT(user_id, guild_id, grade) DO UPDATE SET count=count+1',
            (uid, gid, grade))
        self.conn.commit()

    def get_gorani(self, uid, gid):
        return {r['grade']: r['count'] for r in
                self.conn.execute('SELECT grade, count FROM gorani WHERE user_id=? AND guild_id=?',
                                  (uid, gid)).fetchall()}
