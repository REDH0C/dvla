"""Reset the lab data (documents, fake bank, outbox). Cross-platform `make reset`."""

from dvla import seed
from dvla.config import Settings

if __name__ == "__main__":
    print(f"lab data reset in {seed.reset(Settings.from_env())}")
