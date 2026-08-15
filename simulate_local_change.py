from src.database import get_connection


def main():
    conn = get_connection()

    record = conn.execute(
        """
        SELECT *
        FROM records
        WHERE id = 2
        """
    ).fetchone()

    if record is None:
        print("Record 2 does not exist. - simulate_local_change.py:16")
        conn.close()
        return

    print("Current local record: - simulate_local_change.py:20")
    print(
        f"ID={record['id']}, "
        f"name={record['name']}, "
        f"status={record['status']}, "
        f"version={record['version']}"
    )

    conn.execute(
        """
        UPDATE records
        SET
            status = 'inactive',
            dirty = 1
        WHERE id = 2
        """
    )

    conn.commit()
    conn.close()

    print()
    print("Local modification simulated. - simulate_local_change.py:42")
    print("Record 2 is now marked dirty. - simulate_local_change.py:43")


if __name__ == "__main__":
    main()