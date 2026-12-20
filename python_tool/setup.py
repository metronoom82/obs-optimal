"""
Setup script voor OBS 4K Optimizer.

Installeer met:
    pip install .

Of in development modus:
    pip install -e .
"""

from setuptools import setup, find_packages
from pathlib import Path

# Lees README
readme_path = Path(__file__).parent / "README.md"
long_description = readme_path.read_text(encoding="utf-8") if readme_path.exists() else ""

# Lees requirements
requirements_path = Path(__file__).parent / "requirements.txt"
install_requires = []
if requirements_path.exists():
    with open(requirements_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#"):
                install_requires.append(line)

setup(
    name="obs-4k-optimizer",
    version="1.0.0",
    description="Automatische 4K-opname configuratie voor OBS Studio",
    long_description=long_description,
    long_description_content_type="text/markdown",
    author="OBS 4K Optimizer Team",
    url="https://github.com/jouw-repo/obs-4k-optimizer",
    packages=find_packages(),
    include_package_data=True,
    package_data={
        "obs_4k_optimizer": ["assets/*"],
    },
    install_requires=install_requires,
    python_requires=">=3.10",
    entry_points={
        "console_scripts": [
            "obs-4k-optimizer=obs_4k_optimizer.main:main",
            "obs4koptimizer=obs_4k_optimizer.main:main",
        ],
    },
    classifiers=[
        "Development Status :: 4 - Beta",
        "Environment :: Console",
        "Intended Audience :: End Users/Desktop",
        "License :: OSI Approved :: MIT License",
        "Operating System :: Microsoft :: Windows",
        "Operating System :: Microsoft :: Windows :: Windows 10",
        "Operating System :: Microsoft :: Windows :: Windows 11",
        "Programming Language :: Python :: 3",
        "Programming Language :: Python :: 3.10",
        "Programming Language :: Python :: 3.11",
        "Programming Language :: Python :: 3.12",
        "Topic :: Multimedia :: Video",
        "Topic :: System :: Hardware",
        "Topic :: Utilities",
    ],
    keywords="obs studio 4k recording streaming video encoding hardware optimization",
    project_urls={
        "Bug Reports": "https://github.com/jouw-repo/obs-4k-optimizer/issues",
        "Source": "https://github.com/jouw-repo/obs-4k-optimizer",
    },
)
