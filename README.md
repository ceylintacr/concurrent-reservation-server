# Concurrent Reservation Server

[![Tests](https://github.com/ceylintacr/concurrent-reservation-server/actions/workflows/test.yml/badge.svg)](https://github.com/ceylintacr/concurrent-reservation-server/actions/workflows/test.yml)
![Python](https://img.shields.io/badge/Python-3.11%2B-4A6494)
![Dependencies](https://img.shields.io/badge/dependencies-none-9C3A50)

**English** · [Türkçe](README.tr.md)

What happens when many people try to book the same few slots at once? This project shows it step by step in a simulation, then runs the same requests on real threads.

<p align="center"><img src="docs/demo.gif" alt="Playing a simulation, comparing four scheduling policies and running the requests on real threads" width="860"></p>

## What you can do

- **Play a simulation.** See which worker runs which request, who is waiting and who holds each slot at any millisecond.
- **Change who goes first.** Pick one of four scheduling policies and change the number of workers, the time slice or the switch time.
- **Compare the policies.** Run the same requests under all four and see whose result changes.
- **Use real threads.** Run the requests on up to 16 threads and check that no slot was given away twice.
- **Try your own scenario.** Edit the text in the page or load your own files.

The page works in English and Turkish, with a light and a dark theme.

## Policies

| | Who runs next |
|---|---|
| First come (FCFS) | The request that arrived first |
| Shortest job (SJF) | The request with the least work |
| Priority | The user with the highest role. Waiting raises the priority, so nobody waits forever |
| Round robin (RR) | Everyone in turn, one time slice each |

## Run

Nothing to install, only Python 3.11 or newer.

```bash
python -m reservation_server
```

Then open http://127.0.0.1:8080. To use it without the page:

```bash
python -m reservation_server samples/basic/start.json samples/basic/requests.jsonl          # simulation
python -m reservation_server samples/basic/start.json samples/basic/requests.jsonl --live   # real threads
```

## How the threads stay safe

- Every user and every slot has its own lock, so requests that have nothing to do with each other never wait.
- Locks are always taken in the same order: first the user, then the slots sorted by name. Two package bookings that want the same slots in opposite order cannot block each other forever.
- No lock is held while a request is doing its work, only while its result is written.
- After each run the log is replayed one request at a time. Every result has to come out the same.

## How it is put together

```
├── reservation_server/
│   ├── simulation.py   steps through time and picks the next request
│   ├── rules.py        who may book, cancel or take a package
│   ├── live.py         the same rules with real threads and locks
│   ├── models.py       reads the scenario files
│   ├── web.py          serves the page and its JSON endpoints
│   └── static/         the page, plain HTML, CSS and JavaScript
├── samples/            four scenarios with their expected results
└── tests/
```

A scenario has two files: `start.json` holds the settings, resources and users, `requests.jsonl` holds one request per line. Field names in the files and names in the code are in Turkish.

## Tests

```bash
python -m unittest discover tests
```

The tests compare every sample with its expected results, race 12 threads for the same slots 200 times and make sure a tampered log is caught.

## License

[MIT](LICENSE). The [Outfit](https://github.com/Outfitio/Outfit-Fonts) font is under the SIL Open Font License.
