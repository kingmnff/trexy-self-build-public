"""
TREXY SELF - Database Models (Multi-user version)
"""

SCHEMA = """
-- Users of the management bot
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    username TEXT,
    full_name TEXT,
    joined_at TEXT DEFAULT (datetime('now')),
    subscription_until TEXT,          -- ISO datetime
    referrer_id INTEGER,
    is_banned INTEGER DEFAULT 0,
    language TEXT DEFAULT 'fa',
    diamonds INTEGER DEFAULT 0
);

-- Each user's connected Telegram account (max 1 for normal users)
CREATE TABLE IF NOT EXISTS user_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_id INTEGER NOT NULL,         -- the bot user who owns this session
    phone TEXT,
    session_string TEXT NOT NULL,     -- Telethon StringSession
    tg_user_id INTEGER,               -- the Telegram account's numeric ID
    tg_username TEXT,
    tg_first_name TEXT,
    is_active INTEGER DEFAULT 1,
    connected_at TEXT DEFAULT (datetime('now')),
    last_check TEXT,
    FOREIGN KEY (owner_id) REFERENCES users(user_id)
);

-- Per-session settings (each connected account has its own settings)
CREATE TABLE IF NOT EXISTS session_settings (
    session_id INTEGER PRIMARY KEY,
    self_enabled INTEGER DEFAULT 1,           -- سلف روشن/خاموش
    clock_enabled INTEGER DEFAULT 0,
    clock_target TEXT DEFAULT 'first_name',   -- first_name | last_name | about
    clock_font INTEGER DEFAULT 0,
    clock_interval INTEGER DEFAULT 60,
    original_first_name TEXT DEFAULT '',
    original_last_name TEXT DEFAULT '',
    roar_text TEXT DEFAULT 'غرش',             -- غرش or roar
    piu_text TEXT DEFAULT 'پیو پیو',          -- شلیک / بنگ بنگ / پیو پیو
    meow_text TEXT DEFAULT 'میو',             -- Meow / مع / میو / میاو
    always_online INTEGER DEFAULT 0,          -- همیشه آنلاین
    fake_activity INTEGER DEFAULT 0,          -- فعالیت نمایشی (تایپ جعلی)
    ttl_save_enabled INTEGER DEFAULT 0,       -- ذخیره مدیاهای تایم‌دار
    ttl_save_scope TEXT DEFAULT 'private',    -- private | group | channel | all
    original_about TEXT DEFAULT '',           -- بیو اصلی برای ساعت بیوگرافی
    dog_food_enabled INTEGER DEFAULT 0,       -- غذای سگ (🥩) برای گروه‌های پیوپیو
    dog_food_last TEXT DEFAULT '{}',          -- JSON chat_id -> last iso time
    msg_style_bold INTEGER DEFAULT 0,
    msg_style_italic INTEGER DEFAULT 0,
    msg_style_underline INTEGER DEFAULT 0,
    msg_style_strike INTEGER DEFAULT 0,
    msg_style_spoiler INTEGER DEFAULT 0,
    msg_style_quote INTEGER DEFAULT 0,
    piu_revenge INTEGER DEFAULT 0,            -- انتقام خودکار پیوپیو
    last_diamond_charge TEXT DEFAULT '',
    chico_love_enabled INTEGER DEFAULT 0,
    chico_love_text TEXT DEFAULT 'بوس',
    chico_spouse_id INTEGER DEFAULT 0,
    chico_spouse_name TEXT DEFAULT '',
    chico_spouse_enabled INTEGER DEFAULT 0,
    chico_love_last TEXT DEFAULT '{}',
    catcher_qualities TEXT DEFAULT '{"Divine":1,"CrossVerse":1,"SUPREME":1,"Cataphract":1,"Mystical":1,"Legendary":1,"Rare":1,"Uncommon":1,"Common":1}',
    catcher_qualities_second TEXT DEFAULT '{"Divine":1,"CrossVerse":1,"SUPREME":1,"Cataphract":1,"Mystical":1,"Legendary":1,"Rare":1,"Uncommon":1,"Common":1}',
    catcher_second_bot INTEGER DEFAULT 1,
    comment_enabled INTEGER DEFAULT 0,
    comment_channel TEXT DEFAULT '',
    comment_channel_title TEXT DEFAULT '',
    comment_text TEXT DEFAULT '',
    quick_replies TEXT DEFAULT '[]',
    spam_text TEXT DEFAULT '',
    spam_count INTEGER DEFAULT 5,
    meowie_pishi_enabled INTEGER DEFAULT 0,
    meowie_pishi_last TEXT DEFAULT '{}',
    meowie_fish_enabled INTEGER DEFAULT 0,
    meowie_fish_last TEXT DEFAULT '{}',
    meowie_miniapp_enabled INTEGER DEFAULT 0, -- مینی‌اپ میویی (فعال/غیرفعال)
    meowie_fish_priority TEXT DEFAULT '["یخچال","بده بچه بخوره","بده پیشی بخوره","فروش"]',
    meowie_fridge_priority TEXT DEFAULT '["بده پیشی بخوره","بده بچه بخوره","فروش","بپوخش"]',
    meowie_fridge_state TEXT DEFAULT '{}',
    chico_machine_enabled INTEGER DEFAULT 0,
    chico_machine_last TEXT DEFAULT '{}',
    chico_smuggle_enabled INTEGER DEFAULT 0,
    chico_work_enabled INTEGER DEFAULT 0,
    chico_work_last TEXT DEFAULT '{}',
    chico_lesson_enabled INTEGER DEFAULT 0,
    chico_lesson_last TEXT DEFAULT '{}',
    chico_fail_counts TEXT DEFAULT '{}',
    chico_profit_enabled INTEGER DEFAULT 1,
    delchat_private INTEGER DEFAULT 0,        -- ذخیره پیام پاک‌شده در پیوی
    delchat_group INTEGER DEFAULT 0,          -- ذخیره پیام پاک‌شده در گروه
    delchat_channel INTEGER DEFAULT 0,        -- ذخیره پیام پاک‌شده در چنل
    FOREIGN KEY (session_id) REFERENCES user_sessions(id)
);

-- Per game-type master switch (keeps chat list when off)
CREATE TABLE IF NOT EXISTS game_switches (
    session_id INTEGER NOT NULL,
    game_type TEXT NOT NULL,
    is_enabled INTEGER DEFAULT 1,
    PRIMARY KEY (session_id, game_type),
    FOREIGN KEY (session_id) REFERENCES user_sessions(id)
);

-- NFT access + buy orders (admin grants access)
CREATE TABLE IF NOT EXISTS nft_access (
    user_id INTEGER PRIMARY KEY,
    granted_by INTEGER,
    granted_at TEXT DEFAULT (datetime('now')),
    is_active INTEGER DEFAULT 1
);

CREATE TABLE IF NOT EXISTS nft_orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL,
    owner_id INTEGER NOT NULL,
    gift_name TEXT NOT NULL,
    gift_id TEXT,
    max_stars INTEGER NOT NULL,
    recipient_id INTEGER NOT NULL,
    quantity INTEGER DEFAULT 1,
    bought_count INTEGER DEFAULT 0,
    is_active INTEGER DEFAULT 1,
    created_at TEXT DEFAULT (datetime('now')),
    last_check TEXT,
    FOREIGN KEY (session_id) REFERENCES user_sessions(id)
);

-- Active game tasks (per session + per chat)
CREATE TABLE IF NOT EXISTS game_tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL,
    game_type TEXT NOT NULL,          -- trex, meowie, piu_piu, chico, catcher
    chat_id INTEGER NOT NULL,
    chat_title TEXT,
    interval_seconds INTEGER DEFAULT 300,  -- 5 minutes default
    is_active INTEGER DEFAULT 1,
    last_run TEXT,
    next_run_at TEXT,
    created_at TEXT DEFAULT (datetime('now')),
    UNIQUE(session_id, game_type, chat_id),
    FOREIGN KEY (session_id) REFERENCES user_sessions(id)
);

-- Forced join channels/groups (set by admin)
CREATE TABLE IF NOT EXISTS forced_joins (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id INTEGER NOT NULL UNIQUE,
    chat_username TEXT,
    chat_title TEXT,
    invite_link TEXT,
    is_active INTEGER DEFAULT 1,
    created_at TEXT DEFAULT (datetime('now'))
);

-- Referral tracking
CREATE TABLE IF NOT EXISTS referrals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    referrer_id INTEGER NOT NULL,
    referred_id INTEGER NOT NULL UNIQUE,
    created_at TEXT DEFAULT (datetime('now')),
    FOREIGN KEY (referrer_id) REFERENCES users(user_id),
    FOREIGN KEY (referred_id) REFERENCES users(user_id)
);

-- Global settings
CREATE TABLE IF NOT EXISTS global_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- Activity log
CREATE TABLE IF NOT EXISTS activity_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    action TEXT NOT NULL,
    details TEXT,
    created_at TEXT DEFAULT (datetime('now'))
);

-- Tabchi: scheduled auto-messages to a target chat
CREATE TABLE IF NOT EXISTS tabchi (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL,
    owner_id INTEGER NOT NULL,
    name TEXT DEFAULT '',
    message_text TEXT NOT NULL DEFAULT '',
    target_chat_id INTEGER,
    target_link TEXT DEFAULT '',
    target_title TEXT DEFAULT '',
    interval_seconds INTEGER DEFAULT 300,
    is_active INTEGER DEFAULT 0,
    last_run TEXT,
    next_run_at TEXT,
    created_at TEXT DEFAULT (datetime('now')),
    FOREIGN KEY (session_id) REFERENCES user_sessions(id)
);

CREATE INDEX IF NOT EXISTS idx_sessions_owner ON user_sessions(owner_id);
CREATE INDEX IF NOT EXISTS idx_game_tasks_session ON game_tasks(session_id);
CREATE INDEX IF NOT EXISTS idx_game_tasks_active ON game_tasks(is_active);
CREATE INDEX IF NOT EXISTS idx_tabchi_session ON tabchi(session_id);
CREATE INDEX IF NOT EXISTS idx_tabchi_active ON tabchi(is_active);

CREATE TABLE IF NOT EXISTS referral_rewards (
    referred_id INTEGER PRIMARY KEY,
    referrer_id INTEGER NOT NULL,
    diamonds INTEGER DEFAULT 50,
    rewarded_at TEXT DEFAULT (datetime('now'))
);
"""

