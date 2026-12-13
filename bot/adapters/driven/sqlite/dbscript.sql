-- Database schema for the temporary voice channel bot (SQLite).
--
-- Running this script again is harmless: every statement uses IF NOT EXISTS,
-- so the bot can run it each time it starts.
--
-- Discord IDs (snowflakes) are stored as BIGINT. They fit in a signed 64-bit
-- integer, which is what both SQLite and Postgres use for BIGINT.
--
-- The statements are written so that Postgres also accepts them, to make the
-- planned Postgres repository easier to add.

-- One row for each voice channel the bot created. The row is kept after the
-- channel is deleted, as a record of when it ran: ended_at is NULL while the
-- channel is open, and is set when the channel is deleted. Queries for current
-- channels must therefore filter on ended_at IS NULL.
--
-- Discord owns each channel's current state (name, topic, guest limit, locked,
-- members), so none of it is copied here; see docs/Architecture.md. This table
-- holds only what Discord does not know.
CREATE TABLE IF NOT EXISTS temp_channels (
    -- NOT NULL is required: SQLite otherwise accepts NULL in a primary key
    -- that is not declared exactly as INTEGER PRIMARY KEY.
    channel_id          BIGINT    NOT NULL PRIMARY KEY,        -- Discord voice channel ID
    guild_id            BIGINT    NOT NULL,                    -- Discord server ID
    host_id             BIGINT    NOT NULL,                    -- user who hosts the channel: its creator, or who they handed it to
    -- The name and topic the channel was created with. They are not updated
    -- when the host renames the channel.
    name                TEXT      NOT NULL CHECK (length(name) BETWEEN 1 AND 100),
    topic               TEXT,
    control_message_id  BIGINT,                                -- message holding the host's control buttons
    started_at          TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,  -- UTC, when the channel was created
    -- UTC, when the channel was deleted; NULL while it is open.
    -- Set it with CURRENT_TIMESTAMP in the UPDATE so it has the same format as
    -- started_at: SQLite stores both as text and compares them as text.
    ended_at            TIMESTAMP,
    CHECK (ended_at IS NULL OR ended_at >= started_at)
);

-- A member hosts only one channel at a time (docs/Features.md). The bot checks
-- this before it creates a channel; the index enforces it as well, and lets the
-- bot quickly find the open channel a member hosts. It covers only open
-- channels, so it stays small however many ended channels pile up.
CREATE UNIQUE INDEX IF NOT EXISTS ix_temp_channels_open_host_id
    ON temp_channels (host_id)
    WHERE ended_at IS NULL;
