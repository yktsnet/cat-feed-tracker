-- cat-feed-tracker / 003_weight.sql
-- M3: weight record table

CREATE TABLE cat_weights (
    id           BIGSERIAL PRIMARY KEY,
    cat_id       INTEGER NOT NULL CHECK (cat_id IN (1, 2, 3)),
    weight_kg    NUMERIC(4, 1) NOT NULL,
    recorded_at  DATE NOT NULL DEFAULT (NOW() AT TIME ZONE 'Asia/Tokyo')::DATE,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Several measurements of one cat on the same day are all kept (duplicates are allowed)
-- If the latest value should win, select it with created_at DESC
CREATE INDEX idx_cat_weights_cat_recorded
    ON cat_weights (cat_id, recorded_at DESC, created_at DESC);

-- Cat master list, as a comment (there is no table; cat_id values are constants)
-- 1: たま
-- 2: みけ
-- 3: くろ
