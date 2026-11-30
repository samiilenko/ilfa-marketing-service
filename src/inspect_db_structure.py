
from pathlib import Path
import duckdb


PROJECT_DIR = Path(__file__).resolve().parent.parent
DB_PATH = PROJECT_DIR / "database" / "ilfa.duckdb"


def main():
    if not DB_PATH.exists():
        print("База данных не найдена:", DB_PATH)
        return

    con = duckdb.connect(str(DB_PATH), read_only=True)

    try:
        tables = con.execute("SHOW TABLES").fetchall()

        print("ТАБЛИЦЫ БАЗЫ ILFA")
        print("=" * 50)

        for (table_name,) in tables:
            print(f"\nТАБЛИЦА: {table_name}")
            print("-" * 50)

            columns = con.execute(
                f'DESCRIBE "{table_name}"'
            ).fetchall()

            for column in columns:
                print(f"{column[0]} — {column[1]}")

    finally:
        con.close()


if __name__ == "__main__":
    main()
