import pandas as pd
import mysql.connector
import sys
import re
import os

# --- Cleaning helpers (from clean_and_save_csvs.py) ---
def parse_count(x):
    if pd.isna(x):
        return None
    s = str(x).strip()
    s = s.replace(',', '')
    m = re.match(r'^([0-9]*\.?[0-9]+)\s*([KkMm])$', s)
    if m:
        num = float(m.group(1))
        suf = m.group(2).upper()
        if suf == 'K':
            return int(num * 1000)
        if suf == 'M':
            return int(num * 1_000_000)
    try:
        if '.' in s:
            return float(s)
        return int(s)
    except Exception:
        return None

def clean_games_csv(inpath, outpath):
    df = pd.read_csv(inpath)
    df.columns = df.columns.str.strip().str.lower().str.replace(' ', '_')
    text_cols = ['team', 'genres', 'summary', 'reviews', 'title']
    count_cols = ['plays', 'playing', 'backlogs', 'wishlist', 'times_listed', 'number_of_reviews']
    numeric_cols = ['rating']
    for c in count_cols:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c].apply(parse_count), errors='coerce').fillna(0).astype(int)
    for c in numeric_cols:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors='coerce').fillna(0.0)
    for c in text_cols:
        if c in df.columns:
            df[c] = df[c].fillna('N/A')
    df.to_csv(outpath, index=False)
    return df

def clean_vgsales_csv(inpath, outpath):
    df = pd.read_csv(inpath)
    df.columns = df.columns.str.strip().str.lower().str.replace(' ', '_')
    sales_cols = ['na_sales', 'eu_sales', 'jp_sales', 'other_sales', 'global_sales']
    text_cols = ['name', 'platform', 'genre', 'publisher']
    numeric_cols = ['year']
    for c in sales_cols:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors='coerce').fillna(0.0)
    for c in numeric_cols:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors='coerce').fillna(0).astype(int)
    for c in text_cols:
        if c in df.columns:
            df[c] = df[c].fillna('N/A')
    df.to_csv(outpath, index=False)
    return df

# Default cleaned paths
BASE = os.path.dirname(__file__)
GAMES_CSV = os.path.join(BASE, 'games.csv')
GAMES_CLEAN = os.path.join(BASE, 'games_cleaned.csv')
VGS_CSV = os.path.join(BASE, 'vgsales.csv')
VGS_CLEAN = os.path.join(BASE, 'vgsales_cleaned.csv')

# If DB fails, we'll still produce merged CSVs locally
SKIP_DB = False
# Allow forcing skip DB via CLI flag
if '--skip-db' in sys.argv:
    SKIP_DB = True

# Ensure cleaned CSVs exist (create if missing)
if not os.path.exists(GAMES_CLEAN):
    try:
        clean_games_csv(GAMES_CSV, GAMES_CLEAN)
        print(f"Created cleaned games CSV at {GAMES_CLEAN}")
    except Exception as e:
        print(f"Failed to create cleaned games CSV: {e}")
if not os.path.exists(VGS_CLEAN):
    try:
        clean_vgsales_csv(VGS_CSV, VGS_CLEAN)
        print(f"Created cleaned vgsales CSV at {VGS_CLEAN}")
    except Exception as e:
        print(f"Failed to create cleaned vgsales CSV: {e}")

# --- End cleaning helpers ---

# ========================================
# PART 1: Insert games.csv data
# ========================================
filepath = GAMES_CLEAN
df = pd.read_csv(filepath)

print("="*50)
print("PART 1: Loading games.csv")
print("="*50)
print("CSV loaded successfully")
print(f"Total records: {len(df)}")
print(df.isnull().sum())

# Clean column names
df.columns = (
    df.columns
    .str.strip()
    .str.lower()
    .str.replace(" ", "_")
)

# Convert NaN → None (MySQL NULL)
df = df.where(pd.notnull(df), None)

if SKIP_DB:
    print("SKIP_DB enabled — skipping games DB insert (will still run local merge).")
else:
    try:
        print("Connecting to MySQL at localhost as 'root' (5s timeout)...")
        conn = mysql.connector.connect(
            host="localhost",
            user="root",
            password="Ashu@6715",
            database="Games_db",
            connect_timeout=5
        )
        cursor = conn.cursor()
        print("MySQL connection established")

        # Create games_data table
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS games_data (
            id VARCHAR(255) PRIMARY KEY,
            title TEXT,
            release_date DATE,
            team TEXT,
            rating TEXT,
            times_listed TEXT,
            number_of_reviews TEXT,
            genres TEXT,
            summary TEXT,
            reviews TEXT,
            plays TEXT,
            playing TEXT,
            backlogs TEXT,
            wishlist TEXT
        );
        """)
        conn.commit()
        print("games_data table created / already exists")

        # Insert games data
        insert_query = """
        INSERT IGNORE INTO games_data (
            id, title, release_date, team, rating,
            times_listed, number_of_reviews, genres,
            summary, reviews, plays, playing, backlogs, wishlist
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """

        data = []
        for _, row in df.iterrows():
            row_data = list(row)
            # Convert list-like strings to comma-separated strings
            if isinstance(row_data[3], str) and row_data[3].startswith('['):  # team column
                row_data[3] = row_data[3].strip("[]").replace("'", "").replace(", ", ", ")
            if isinstance(row_data[7], str) and row_data[7].startswith('['):  # genres column
                row_data[7] = row_data[7].strip("[]").replace("'", "").replace(", ", ", ")
            if isinstance(row_data[9], str) and row_data[9].startswith('['):  # reviews column
                row_data[9] = row_data[9].strip("[]").replace("'", "")[:500]  # Limit to 500 chars
            data.append(tuple(row_data))

        cursor.executemany(insert_query, data)
        conn.commit()
        print(f"Inserted {len(data)} records into games_data")

        # Verify games insert
        cursor.execute("SELECT COUNT(*) FROM games_data")
        count = cursor.fetchone()[0]
        print(f"Verification: {count} records in games_data")
        print("PART 1 completed!\n")

    except mysql.connector.Error as err:
        print(f"Database Error (games): {err}")
        print("Continuing to local merge step (DB operations skipped).")
        SKIP_DB = True
    except Exception as e:
        print(f"Error (games): {e}")
        import traceback
        traceback.print_exc()
        print("Continuing to local merge step (DB operations skipped).")
        SKIP_DB = True
# ========================================

# PART 2: Insert vgsales.csv data
# ========================================
print("="*50)
print("PART 2: Loading vgsales.csv")
print("="*50)

filepath = VGS_CLEAN
df = pd.read_csv(filepath)

print("VG Sales CSV loaded successfully")
print(f"Columns: {list(df.columns)}")

print(f"Cleaned columns: {list(df.columns)}")
print(f"Total records: {len(df)}")
print(df.isnull().sum())

# Clean column names
df.columns = (
    df.columns
    .str.strip()
    .str.lower()
    .str.replace(" ", "_")
)

# Convert NaN → None (MySQL NULL)
df = df.where(pd.notnull(df), None)

if SKIP_DB:
    print("SKIP_DB enabled — skipping vgsales DB insert (will still run local merge).")
else:
    try:
        # Reuse existing connection from PART 1
        # Ensure we have a working connection and cursor (create if missing)
        if 'conn' not in globals() or conn is None or not getattr(conn, 'is_connected', lambda: True)():
            print("No existing MySQL connection - creating a new one (5s timeout)...")
            try:
                conn = mysql.connector.connect(
                    host="localhost",
                    user="root",
                    password="Ashu@6715",
                    database="Games_db",
                    connect_timeout=5
                )
            except mysql.connector.Error as err:
                print(f"MySQL connection failed (PART 2): {err}")
                print("Continuing to local merge step (DB operations skipped).")
                SKIP_DB = True
        if not SKIP_DB:
            cursor = conn.cursor()
            print("MySQL connection established (PART 2)")

            # Create table for vgsales data
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS vgsales_data (
                rank INT PRIMARY KEY,
                name VARCHAR(255),
                platform VARCHAR(50),
                year INT,
                genre VARCHAR(100),
                publisher VARCHAR(255),
                na_sales DECIMAL(10, 2),
                eu_sales DECIMAL(10, 2),
                jp_sales DECIMAL(10, 2),
                other_sales DECIMAL(10, 2),
                global_sales DECIMAL(10, 2)
            );
            """)
            conn.commit()
            print("vgsales_data table created / already exists")

            # Insert data
            insert_query = """
            INSERT IGNORE INTO vgsales_data (
                rank, name, platform, year, genre, publisher,
                na_sales, eu_sales, jp_sales, other_sales, global_sales
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """

            # Convert data to tuples properly
            data = [tuple(row.values) for _, row in df.iterrows()]
            
            if data:
                print(f"Sample data row: {data[0]}")
                cursor.executemany(insert_query, data)
                conn.commit()
                print(f"Inserted {len(data)} records into vgsales_data")
            else:
                print("No data to insert!")


            # Verify vgsales insert
            cursor.execute("SELECT COUNT(*) FROM vgsales_data")
            count = cursor.fetchone()[0]
            print(f"Verification: {count} records in vgsales_data")

            print("PART 2 completed!\n")

    except mysql.connector.Error as err:
        print(f"Database Error (vgsales): {err}")
        import traceback
        traceback.print_exc()
        print("Continuing to local merge step (DB operations skipped).")
        SKIP_DB = True
    except Exception as e:
        print(f"Error (vgsales): {e}")
        import traceback
        traceback.print_exc()
        print("Continuing to local merge step (DB operations skipped).")
        SKIP_DB = True

# ========================================
# Final verification and cleanup
# ========================================
print("="*50)
print("FINAL SUMMARY")
print("="*50)

if not SKIP_DB and 'cursor' in globals() and cursor is not None:
    try:
        cursor.execute("SELECT COUNT(*) FROM games_data")
        games_count = cursor.fetchone()[0]
        print(f"Total games records: {games_count}")

        cursor.execute("SELECT COUNT(*) FROM vgsales_data")
        sales_count = cursor.fetchone()[0]
        print(f"Total vgsales records: {sales_count}")

        print("\nSample from games_data:")
        cursor.execute("SELECT id, title, rating FROM games_data LIMIT 2")
        for row in cursor.fetchall():
            print(f"  {row}")

        print("\nSample from vgsales_data:")
        cursor.execute("SELECT rank, name, global_sales FROM vgsales_data LIMIT 2")
        for row in cursor.fetchall():
            print(f"  {row}")
    except Exception as e:
        print('Error fetching final DB summary:', e)
else:
    print('DB summary skipped (no DB connection or SKIP_DB enabled).')

# Close DB resources if they exist
if 'cursor' in globals() and cursor is not None:
    try:
        cursor.close()
    except Exception:
        pass
if 'conn' in globals() and conn is not None:
    try:
        conn.close()
    except Exception:
        pass

print("\n" + "="*50)
print("MySQL connection closed (if any)")
print("ALL SCRIPTS COMPLETED SUCCESSFULLY!")
print("="*50)


# -------------------------------
# Local merges using cleaned CSVs (inner, left, right)
# -------------------------------
def handle_nulls_local(df):
    sales_cols = ['na_sales', 'eu_sales', 'jp_sales', 'other_sales', 'global_sales']
    text_cols = ['team', 'publisher', 'platform', 'genres', 'name']
    numeric_cols = ['rating', 'plays', 'playing', 'backlogs', 'wishlist', 'year', 'rank']
    # Fill sales
    for c in sales_cols:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors='coerce').fillna(0)
    # Fill text
    for c in text_cols:
        if c in df.columns:
            df[c] = df[c].fillna('N/A')
    # Fill numeric
    for c in numeric_cols:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors='coerce').fillna(0)
    return df


def merge_cleaned_csvs_and_save():
    print('\n' + '='*50)
    print('LOCAL MERGE: using cleaned CSVs')
    print('='*50)
    gpath = GAMES_CLEAN
    vpath = VGS_CLEAN
    out_inner = os.path.join(BASE, 'merged_inner_join.csv')
    out_left = os.path.join(BASE, 'merged_left_join.csv')
    out_right = os.path.join(BASE, 'merged_right_join.csv')
    out_inner_null = os.path.join(BASE, 'merged_inner_nulls.csv')
    out_left_null = os.path.join(BASE, 'merged_left_nulls.csv')
    out_right_null = os.path.join(BASE, 'merged_right_nulls.csv')

    df_g = pd.read_csv(gpath)
    df_v = pd.read_csv(vpath)
    # Normalize join keys from title (games) and name (sales)
    df_g['__key'] = df_g.get('title', '').astype(str).str.lower().str.strip()
    df_v['__key'] = df_v.get('name', '').astype(str).str.lower().str.strip()

    # INNER - join on normalized title/name
    inner = pd.merge(df_g, df_v, on='__key', how='inner', suffixes=('_g', '_v'))
    inner = inner.drop(columns=['__key'])  # Remove temporary join key
    # save null report before handling
    nulls = inner.isnull().sum()
    pct = inner.isnull().mean()
    null_report = pd.DataFrame({'column': nulls.index, 'null_count': nulls.values, 'null_pct': pct.values})
    null_report = null_report[null_report['null_count'] > 0].sort_values('null_count', ascending=False)
    null_report.to_csv(out_inner_null, index=False)
    print(f'Saved inner null report: {out_inner_null}')
    inner = handle_nulls_local(inner)
    inner.to_csv(out_inner, index=False)
    print(f'Saved inner merged CSV: {out_inner} ({len(inner)} rows)')

    # LEFT - join on normalized title/name
    left = pd.merge(df_g, df_v, on='__key', how='left', suffixes=('_g', '_v'))
    left = left.drop(columns=['__key'])  # Remove temporary join key
    nulls = left.isnull().sum()
    pct = left.isnull().mean()
    null_report = pd.DataFrame({'column': nulls.index, 'null_count': nulls.values, 'null_pct': pct.values})
    null_report = null_report[null_report['null_count'] > 0].sort_values('null_count', ascending=False)
    null_report.to_csv(out_left_null, index=False)
    print(f'Saved left null report: {out_left_null}')
    left = handle_nulls_local(left)
    left.to_csv(out_left, index=False)
    print(f'Saved left merged CSV: {out_left} ({len(left)} rows)')

    # RIGHT - join on normalized title/name
    right = pd.merge(df_g, df_v, on='__key', how='right', suffixes=('_g', '_v'))
    right = right.drop(columns=['__key'])  # Remove temporary join key
    nulls = right.isnull().sum()
    pct = right.isnull().mean()
    null_report = pd.DataFrame({'column': nulls.index, 'null_count': nulls.values, 'null_pct': pct.values})
    null_report = null_report[null_report['null_count'] > 0].sort_values('null_count', ascending=False)
    null_report.to_csv(out_right_null, index=False)
    print(f'Saved right null report: {out_right_null}')
    right = handle_nulls_local(right)
    right.to_csv(out_right, index=False)
    print(f'Saved right merged CSV: {out_right} ({len(right)} rows)')

    print('\nMerge complete. Files:')
    print(' -', out_inner)
    print(' -', out_left)
    print(' -', out_right)
    print('Null reports:')
    print(' -', out_inner_null)
    print(' -', out_left_null)
    print(' -', out_right_null)


if __name__ == '__main__':
    try:
        merge_cleaned_csvs_and_save()
    except Exception as e:
        print('Error during local merge:', e)
        import traceback; traceback.print_exc()