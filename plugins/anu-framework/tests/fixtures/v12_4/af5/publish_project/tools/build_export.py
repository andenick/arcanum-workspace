"""Synthetic in-tree export builder (fixture): answers --help, does nothing else."""
import argparse

if __name__ == "__main__":
    argparse.ArgumentParser(description="synthetic export builder").parse_args()
