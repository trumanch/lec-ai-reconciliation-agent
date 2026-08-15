from src.database import initialise_database
from src.reconciler import reconcile


def main():
    initialise_database()
    reconcile()


if __name__ == "__main__":
    main()