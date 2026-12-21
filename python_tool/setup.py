"""
Setup script voor OBS 4K Optimizer.

Installeer vanuit de map `python_tool`:
    pip install .

Of in development modus:
    pip install -e . -r requirements-dev.txt
"""

from pathlib import Path

from setuptools import find_packages, setup

here = Path(__file__).resolve().parent

readme_path = here / "README.md"
long_description = readme_path.read_text(encoding="utf-8") if readme_path.exists() else ""

requirements_path = here / "requirements.txt"
install_requires = []
if requirements_path.exists():
    for raw_line in requirements_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if line and not line.startswith("#") and not line.startswith("-"):
            install_requires.append(line)

setup(
    name="obs-4k-optimizer",
    version="1.0.0",
    description="Automatische 4K-opname configuratie voor OBS Studio (apart profiel + scene-kopie)",
    long_description=long_description,
    long_description_content_type="text/markdown",
    author="OBS 4K Optimizer Team",
    url="https://github.com/metronoom82/obs-optimal",
    packages=find_packages(where=str(here)),
    package_dir={"": str(here)},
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
        "Bug Reports": "https://github.com/metronoom82/obs-optimal/issues",
        "Source": "https://github.com/metronoom82/obs-optimal",
    },
)
