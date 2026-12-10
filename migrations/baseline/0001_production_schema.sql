CREATE TABLE about_contributors (
    id integer NOT NULL,
    user_id integer NOT NULL,
    role character varying(200),
    display_order integer DEFAULT 0 NOT NULL,
    created_at timestamp without time zone DEFAULT now() NOT NULL
);

CREATE SEQUENCE about_contributors_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE about_contributors_id_seq OWNED BY about_contributors.id;

CREATE TABLE announcements (
    id integer NOT NULL,
    title character varying(300) NOT NULL,
    content text NOT NULL,
    pinned boolean DEFAULT false NOT NULL,
    created_at timestamp without time zone DEFAULT now() NOT NULL,
    updated_at timestamp without time zone DEFAULT now() NOT NULL
);

CREATE SEQUENCE announcements_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE announcements_id_seq OWNED BY announcements.id;

CREATE TABLE artists (
    id integer NOT NULL,
    artist_type text,
    name_default text,
    name_default_lang text,
    name_english text,
    name_japanese text,
    name_romaji text,
    picture_mime text,
    picture_url_original text,
    picture_url_thumb text,
    external_links text,
    last_update_time text,
    introduction text,
    introduction_en text,
    introduction_ja text,
    introduction_editor_id integer,
    introduction_updated_at text
);

CREATE SEQUENCE artists_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE artists_id_seq OWNED BY artists.id;

CREATE TABLE daily_snapshots (
    date text NOT NULL,
    song_id integer NOT NULL,
    niconico_views bigint,
    youtube_views bigint
);

CREATE TABLE oauth_accounts (
    user_id integer NOT NULL,
    provider character varying NOT NULL,
    provider_account_id character varying NOT NULL
);

CREATE TABLE official_lives (
    id integer NOT NULL,
    name character varying(200) NOT NULL,
    slug character varying(200) NOT NULL,
    description text,
    cover_url character varying(500),
    display_order integer,
    created_at character varying
);

CREATE SEQUENCE official_lives_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE official_lives_id_seq OWNED BY official_lives.id;

CREATE TABLE playlist_favorites (
    playlist_id integer NOT NULL,
    user_id integer NOT NULL
);

CREATE TABLE playlist_songs (
    playlist_id integer NOT NULL,
    song_id integer NOT NULL,
    "position" integer NOT NULL,
    added_at character varying
);

CREATE TABLE playlists (
    id integer NOT NULL,
    user_id integer NOT NULL,
    title character varying NOT NULL,
    description text,
    cover_url character varying,
    is_public integer,
    created_at character varying,
    updated_at character varying,
    live_id integer,
    live_display_order integer DEFAULT 0
);

CREATE SEQUENCE playlists_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE playlists_id_seq OWNED BY playlists.id;

CREATE TABLE ranking_cache (
    id integer NOT NULL,
    cache_key character varying NOT NULL,
    data text NOT NULL,
    updated_at character varying NOT NULL
);

CREATE SEQUENCE ranking_cache_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE ranking_cache_id_seq OWNED BY ranking_cache.id;

CREATE TABLE report_upvotes (
    report_id integer NOT NULL,
    user_id integer NOT NULL,
    created_at timestamp without time zone DEFAULT now() NOT NULL
);

CREATE TABLE reports (
    id integer NOT NULL,
    user_id integer NOT NULL,
    report_type character varying(20) NOT NULL,
    title character varying(300) NOT NULL,
    description text,
    status character varying(20) DEFAULT 'open'::character varying NOT NULL,
    created_at timestamp without time zone DEFAULT now() NOT NULL
);

CREATE SEQUENCE reports_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE reports_id_seq OWNED BY reports.id;

CREATE TABLE roadmap_items (
    id integer NOT NULL,
    title character varying(300) NOT NULL,
    description text,
    status character varying(20) DEFAULT 'planned'::character varying NOT NULL,
    display_order integer DEFAULT 0 NOT NULL,
    created_at timestamp without time zone DEFAULT now() NOT NULL,
    event_date character varying(20),
    title_zh_tw character varying(300),
    title_ja character varying(300),
    description_zh_tw text,
    description_ja text
);

CREATE SEQUENCE roadmap_items_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE roadmap_items_id_seq OWNED BY roadmap_items.id;

CREATE TABLE site_views (
    id integer NOT NULL,
    page_name character varying NOT NULL,
    ip_address character varying NOT NULL,
    created_at character varying NOT NULL
);

CREATE SEQUENCE site_views_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE site_views_id_seq OWNED BY site_views.id;

CREATE TABLE song_artists (
    song_id integer NOT NULL,
    artist_id integer NOT NULL
);

CREATE TABLE song_comments (
    id integer NOT NULL,
    song_id integer NOT NULL,
    user_id integer NOT NULL,
    content text NOT NULL,
    created_at character varying NOT NULL,
    updated_at character varying
);

CREATE SEQUENCE song_comments_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE song_comments_id_seq OWNED BY song_comments.id;

CREATE TABLE song_tags (
    song_id integer NOT NULL,
    tag_id integer NOT NULL
);

CREATE TABLE song_votes (
    id integer NOT NULL,
    song_id integer NOT NULL,
    vote_type character varying NOT NULL,
    ip_address character varying NOT NULL,
    created_at character varying NOT NULL
);

CREATE SEQUENCE song_votes_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE song_votes_id_seq OWNED BY song_votes.id;

CREATE TABLE songs (
    id integer NOT NULL,
    name_english text,
    name_japanese text,
    name_romaji text,
    song_type text,
    length_seconds bigint,
    artist_ids text,
    publish_date text,
    original_song_id bigint,
    pv_data text,
    tag_ids text,
    niconico_views bigint DEFAULT 0,
    youtube_views bigint DEFAULT 0,
    niconico_history text DEFAULT '[]'::text,
    youtube_history text DEFAULT '[]'::text,
    last_update_time text,
    excluded_from_ranking boolean DEFAULT false NOT NULL,
    introduction text,
    introduction_en text,
    introduction_ja text,
    introduction_editor_id integer,
    introduction_updated_at text,
    removed_from_vocadb_at text
)
WITH (autovacuum_vacuum_scale_factor='0.02', autovacuum_vacuum_cost_delay='0', toast.autovacuum_vacuum_scale_factor='0.02', toast.autovacuum_vacuum_cost_delay='0');

CREATE SEQUENCE songs_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE songs_id_seq OWNED BY songs.id;

CREATE TABLE statistic_cache (
    id integer NOT NULL,
    cache_key character varying NOT NULL,
    data text NOT NULL,
    updated_at character varying NOT NULL
);

CREATE SEQUENCE statistic_cache_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE statistic_cache_id_seq OWNED BY statistic_cache.id;

CREATE TABLE system_cache (
    key_name text NOT NULL,
    json_data text,
    last_updated text
);

CREATE TABLE user_favorite_artists (
    id integer NOT NULL,
    user_id integer NOT NULL,
    artist_id integer NOT NULL,
    created_at character varying NOT NULL
);

CREATE SEQUENCE user_favorite_artists_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE user_favorite_artists_id_seq OWNED BY user_favorite_artists.id;

CREATE TABLE user_favorite_songs (
    id integer NOT NULL,
    user_id integer NOT NULL,
    song_id integer NOT NULL,
    created_at character varying NOT NULL
);

CREATE SEQUENCE user_favorite_songs_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE user_favorite_songs_id_seq OWNED BY user_favorite_songs.id;

CREATE TABLE users (
    id integer NOT NULL,
    email character varying NOT NULL,
    name character varying,
    picture_url character varying,
    created_at character varying,
    country character varying,
    age_range character varying,
    last_login character varying,
    is_admin boolean DEFAULT false,
    contact_email character varying(255),
    social_x character varying(500),
    social_instagram character varying(500),
    social_facebook character varying(500),
    about_title character varying(100),
    social_discord character varying(500),
    paypal_url character varying(500),
    is_editor boolean DEFAULT false
);

CREATE SEQUENCE users_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE users_id_seq OWNED BY users.id;

ALTER TABLE ONLY about_contributors ALTER COLUMN id SET DEFAULT nextval('about_contributors_id_seq'::regclass);

ALTER TABLE ONLY announcements ALTER COLUMN id SET DEFAULT nextval('announcements_id_seq'::regclass);

ALTER TABLE ONLY artists ALTER COLUMN id SET DEFAULT nextval('artists_id_seq'::regclass);

ALTER TABLE ONLY official_lives ALTER COLUMN id SET DEFAULT nextval('official_lives_id_seq'::regclass);

ALTER TABLE ONLY playlists ALTER COLUMN id SET DEFAULT nextval('playlists_id_seq'::regclass);

ALTER TABLE ONLY ranking_cache ALTER COLUMN id SET DEFAULT nextval('ranking_cache_id_seq'::regclass);

ALTER TABLE ONLY reports ALTER COLUMN id SET DEFAULT nextval('reports_id_seq'::regclass);

ALTER TABLE ONLY roadmap_items ALTER COLUMN id SET DEFAULT nextval('roadmap_items_id_seq'::regclass);

ALTER TABLE ONLY site_views ALTER COLUMN id SET DEFAULT nextval('site_views_id_seq'::regclass);

ALTER TABLE ONLY song_comments ALTER COLUMN id SET DEFAULT nextval('song_comments_id_seq'::regclass);

ALTER TABLE ONLY song_votes ALTER COLUMN id SET DEFAULT nextval('song_votes_id_seq'::regclass);

ALTER TABLE ONLY songs ALTER COLUMN id SET DEFAULT nextval('songs_id_seq'::regclass);

ALTER TABLE ONLY statistic_cache ALTER COLUMN id SET DEFAULT nextval('statistic_cache_id_seq'::regclass);

ALTER TABLE ONLY user_favorite_artists ALTER COLUMN id SET DEFAULT nextval('user_favorite_artists_id_seq'::regclass);

ALTER TABLE ONLY user_favorite_songs ALTER COLUMN id SET DEFAULT nextval('user_favorite_songs_id_seq'::regclass);

ALTER TABLE ONLY users ALTER COLUMN id SET DEFAULT nextval('users_id_seq'::regclass);

ALTER TABLE ONLY about_contributors
    ADD CONSTRAINT about_contributors_pkey PRIMARY KEY (id);

ALTER TABLE ONLY about_contributors
    ADD CONSTRAINT about_contributors_user_id_key UNIQUE (user_id);

ALTER TABLE ONLY announcements
    ADD CONSTRAINT announcements_pkey PRIMARY KEY (id);

ALTER TABLE ONLY artists
    ADD CONSTRAINT artists_pkey PRIMARY KEY (id);

ALTER TABLE ONLY daily_snapshots
    ADD CONSTRAINT daily_snapshots_pkey PRIMARY KEY (date, song_id);

ALTER TABLE ONLY oauth_accounts
    ADD CONSTRAINT oauth_accounts_pkey PRIMARY KEY (user_id, provider, provider_account_id);

ALTER TABLE ONLY official_lives
    ADD CONSTRAINT official_lives_pkey PRIMARY KEY (id);

ALTER TABLE ONLY official_lives
    ADD CONSTRAINT official_lives_slug_key UNIQUE (slug);

ALTER TABLE ONLY playlist_favorites
    ADD CONSTRAINT playlist_favorites_pkey PRIMARY KEY (playlist_id, user_id);

ALTER TABLE ONLY playlist_songs
    ADD CONSTRAINT playlist_songs_pkey PRIMARY KEY (playlist_id, song_id);

ALTER TABLE ONLY playlists
    ADD CONSTRAINT playlists_pkey PRIMARY KEY (id);

ALTER TABLE ONLY ranking_cache
    ADD CONSTRAINT ranking_cache_pkey PRIMARY KEY (id);

ALTER TABLE ONLY report_upvotes
    ADD CONSTRAINT report_upvotes_pkey PRIMARY KEY (report_id, user_id);

ALTER TABLE ONLY reports
    ADD CONSTRAINT reports_pkey PRIMARY KEY (id);

ALTER TABLE ONLY roadmap_items
    ADD CONSTRAINT roadmap_items_pkey PRIMARY KEY (id);

ALTER TABLE ONLY site_views
    ADD CONSTRAINT site_views_pkey PRIMARY KEY (id);

ALTER TABLE ONLY song_artists
    ADD CONSTRAINT song_artists_pkey PRIMARY KEY (song_id, artist_id);

ALTER TABLE ONLY song_comments
    ADD CONSTRAINT song_comments_pkey PRIMARY KEY (id);

ALTER TABLE ONLY song_tags
    ADD CONSTRAINT song_tags_pkey PRIMARY KEY (song_id, tag_id);

ALTER TABLE ONLY song_votes
    ADD CONSTRAINT song_votes_pkey PRIMARY KEY (id);

ALTER TABLE ONLY songs
    ADD CONSTRAINT songs_pkey PRIMARY KEY (id);

ALTER TABLE ONLY statistic_cache
    ADD CONSTRAINT statistic_cache_pkey PRIMARY KEY (id);

ALTER TABLE ONLY system_cache
    ADD CONSTRAINT system_cache_pkey PRIMARY KEY (key_name);

ALTER TABLE ONLY user_favorite_artists
    ADD CONSTRAINT user_favorite_artists_pkey PRIMARY KEY (id);

ALTER TABLE ONLY user_favorite_songs
    ADD CONSTRAINT user_favorite_songs_pkey PRIMARY KEY (id);

ALTER TABLE ONLY users
    ADD CONSTRAINT users_pkey PRIMARY KEY (id);

CREATE INDEX idx_artists_artist_type ON artists USING btree (artist_type);

CREATE INDEX idx_daily_snapshots_date ON daily_snapshots USING btree (date);

CREATE INDEX idx_daily_snapshots_song_date ON daily_snapshots USING btree (song_id, date);

CREATE INDEX idx_reports_user_id ON reports USING btree (user_id);

CREATE INDEX idx_song_artists_artist_id ON song_artists USING btree (artist_id);

CREATE INDEX idx_songs_publish_date ON songs USING btree (publish_date);

CREATE INDEX idx_songs_publish_date_type ON songs USING btree (publish_date, song_type);

CREATE INDEX idx_songs_song_type ON songs USING btree (song_type);

CREATE INDEX ix_official_lives_id ON official_lives USING btree (id);

CREATE INDEX ix_playlists_id ON playlists USING btree (id);

CREATE INDEX ix_playlists_user_id ON playlists USING btree (user_id);

CREATE UNIQUE INDEX ix_ranking_cache_cache_key ON ranking_cache USING btree (cache_key);

CREATE INDEX ix_site_views_page_name ON site_views USING btree (page_name);

CREATE INDEX ix_song_comments_song_id ON song_comments USING btree (song_id);

CREATE INDEX ix_song_comments_user_id ON song_comments USING btree (user_id);

CREATE INDEX ix_song_votes_song_id ON song_votes USING btree (song_id);

CREATE UNIQUE INDEX ix_statistic_cache_cache_key ON statistic_cache USING btree (cache_key);

CREATE INDEX ix_user_favorite_artists_artist_id ON user_favorite_artists USING btree (artist_id);

CREATE INDEX ix_user_favorite_artists_user_id ON user_favorite_artists USING btree (user_id);

CREATE INDEX ix_user_favorite_songs_song_id ON user_favorite_songs USING btree (song_id);

CREATE INDEX ix_user_favorite_songs_user_id ON user_favorite_songs USING btree (user_id);

CREATE UNIQUE INDEX ix_users_email ON users USING btree (email);

CREATE INDEX ix_users_id ON users USING btree (id);

ALTER TABLE ONLY about_contributors
    ADD CONSTRAINT about_contributors_user_id_fkey FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE;

ALTER TABLE ONLY artists
    ADD CONSTRAINT artists_introduction_editor_id_fkey FOREIGN KEY (introduction_editor_id) REFERENCES users(id);

ALTER TABLE ONLY daily_snapshots
    ADD CONSTRAINT daily_snapshots_song_id_fkey FOREIGN KEY (song_id) REFERENCES songs(id) ON DELETE CASCADE;

ALTER TABLE ONLY oauth_accounts
    ADD CONSTRAINT oauth_accounts_user_id_fkey FOREIGN KEY (user_id) REFERENCES users(id);

ALTER TABLE ONLY playlist_favorites
    ADD CONSTRAINT playlist_favorites_playlist_id_fkey FOREIGN KEY (playlist_id) REFERENCES playlists(id);

ALTER TABLE ONLY playlist_favorites
    ADD CONSTRAINT playlist_favorites_user_id_fkey FOREIGN KEY (user_id) REFERENCES users(id);

ALTER TABLE ONLY playlist_songs
    ADD CONSTRAINT playlist_songs_playlist_id_fkey FOREIGN KEY (playlist_id) REFERENCES playlists(id);

ALTER TABLE ONLY playlists
    ADD CONSTRAINT playlists_live_id_fkey FOREIGN KEY (live_id) REFERENCES official_lives(id) ON DELETE SET NULL;

ALTER TABLE ONLY playlists
    ADD CONSTRAINT playlists_user_id_fkey FOREIGN KEY (user_id) REFERENCES users(id);

ALTER TABLE ONLY report_upvotes
    ADD CONSTRAINT report_upvotes_report_id_fkey FOREIGN KEY (report_id) REFERENCES reports(id) ON DELETE CASCADE;

ALTER TABLE ONLY report_upvotes
    ADD CONSTRAINT report_upvotes_user_id_fkey FOREIGN KEY (user_id) REFERENCES users(id);

ALTER TABLE ONLY reports
    ADD CONSTRAINT reports_user_id_fkey FOREIGN KEY (user_id) REFERENCES users(id);

ALTER TABLE ONLY song_artists
    ADD CONSTRAINT song_artists_artist_id_fkey FOREIGN KEY (artist_id) REFERENCES artists(id) ON DELETE CASCADE;

ALTER TABLE ONLY song_artists
    ADD CONSTRAINT song_artists_song_id_fkey FOREIGN KEY (song_id) REFERENCES songs(id) ON DELETE CASCADE;

ALTER TABLE ONLY song_comments
    ADD CONSTRAINT song_comments_song_id_fkey FOREIGN KEY (song_id) REFERENCES songs(id);

ALTER TABLE ONLY song_comments
    ADD CONSTRAINT song_comments_user_id_fkey FOREIGN KEY (user_id) REFERENCES users(id);

ALTER TABLE ONLY song_tags
    ADD CONSTRAINT song_tags_song_id_fkey FOREIGN KEY (song_id) REFERENCES songs(id) ON DELETE CASCADE;

ALTER TABLE ONLY song_votes
    ADD CONSTRAINT song_votes_song_id_fkey FOREIGN KEY (song_id) REFERENCES songs(id);

ALTER TABLE ONLY songs
    ADD CONSTRAINT songs_introduction_editor_id_fkey FOREIGN KEY (introduction_editor_id) REFERENCES users(id);

ALTER TABLE ONLY user_favorite_artists
    ADD CONSTRAINT user_favorite_artists_user_id_fkey FOREIGN KEY (user_id) REFERENCES users(id);

ALTER TABLE ONLY user_favorite_songs
    ADD CONSTRAINT user_favorite_songs_song_id_fkey FOREIGN KEY (song_id) REFERENCES songs(id);

ALTER TABLE ONLY user_favorite_songs
    ADD CONSTRAINT user_favorite_songs_user_id_fkey FOREIGN KEY (user_id) REFERENCES users(id);


