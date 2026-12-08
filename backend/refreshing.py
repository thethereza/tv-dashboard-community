"""Independent provider workers: slow network feeds cannot stall music."""
import asyncio
import json

PERIODS = {
    'audio': 5, 'mpd': 1, 'spotify': 1, 'environment': 5, 'emails': 5,
    'sensor_readings': 5, 'sensor_history': 300,
    'calendars': 300, 'news': 900, 'weather': 600,
    'weather_history': 300, 'weather_rain_history': 300,
    'weather_observations': 600, 'weather_gusts': 600,
}


async def provider_loop(name, period, cache, configuration, wake):
    while True:
        wake.clear()
        started = asyncio.get_running_loop().time()
        effective_period = period
        try:
            config = configuration()
            if config is not None:
                if name in {'mpd','spotify'} and name != config.get('music_source','spotify'):
                    effective_period = 5
                await asyncio.to_thread(cache.refresh_one, name, config)
        except Exception:
            pass  # Cache adapters expose failures as stale/unavailable, never private URLs.
        delay = max(.05, effective_period - (asyncio.get_running_loop().time()-started))
        try:
            await asyncio.wait_for(wake.wait(), timeout=delay)
        except asyncio.TimeoutError:
            pass


async def watch_configuration(configuration, wakes):
    try:
        previous = json.dumps(configuration(), sort_keys=True)
    except Exception:
        previous = None
    while True:
        try:
            signature = json.dumps(configuration(), sort_keys=True)
            if signature != previous:
                previous = signature
                for wake in wakes:
                    wake.set()
        except Exception:
            pass
        await asyncio.sleep(2)


def start_workers(cache, configuration):
    wakes = [asyncio.Event() for _ in PERIODS]
    tasks = [asyncio.create_task(provider_loop(name, period, cache, configuration, wake)) for (name,period),wake in zip(PERIODS.items(), wakes)]
    tasks.append(asyncio.create_task(watch_configuration(configuration,wakes)))
    return tasks
