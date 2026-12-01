#!/usr/bin/python

# seven-segment module Main function
# Author: Eddy Ferre - ferree@seattleu.edu

from traceback import print_exc
from sys import stdout
from os import path
from re import compile
from argparse import ArgumentParser
from threading import Timer, Thread
from time import monotonic, sleep
from math import ceil

from .display import *
from .clock import Clock


class CountdownTimer(Thread):
    """Counts down from `seconds`, showing MM:SS with a blinking colon.
    At 00:00 the LED blinks until the button is pressed."""

    def __init__(self, seconds):
        super().__init__()
        self.got_interrupted = False
        self.blink_on = True
        self.led_on = True
        self.finished = False
        self.alarm_active = False
        self.now = ""
        self.deadline = monotonic() + seconds

    def run(self):
        self.update_time()
        self.blink_colon()
        self.monitor_button()
        while not self.got_interrupted:
            clock_displays(self.now)
        clear_displays()
        set_led(False)

    # Recompute remaining time every 100 ms (monotonic clock, so no drift)
    def update_time(self):
        if not self.got_interrupted:
            remaining = max(0, ceil(self.deadline - monotonic()))
            self.now = f"{remaining // 60:02d}{remaining % 60:02d}"
            if remaining == 0 and not self.finished:
                self.finished = True
                self.alarm_active = True
                self.blink_led()
            Timer(0.1, self.update_time).start()

    # Event function to toggle the colon LED, blink period of 1 second
    def blink_colon(self):
        if not self.got_interrupted:
            self.blink_on = not self.blink_on
            set_colon(self.blink_on)
            Timer(0.5, self.blink_colon).start()

    # LED blinks (1 s period) from 00:00 until the button is pressed
    def blink_led(self):
        if not self.got_interrupted and self.alarm_active:
            set_led(self.led_on)
            self.led_on = not self.led_on
            Timer(0.5, self.blink_led).start()

    def monitor_button(self):
        if not self.got_interrupted:
            if self.alarm_active and get_button_pressed():
                self.alarm_active = False
                set_led(False)
            Timer(0.1, self.monitor_button).start()

    def stop(self):
        self.got_interrupted = True
        self.alarm_active = False
        clear_displays()
        set_led(False)


class Stopwatch(Thread):
    """States (advance on each button press-and-release):
         IDLE    -> display 000.0, LED off
         RUNNING -> counting up (100 ms resolution), LED blinking
         STOPPED -> time frozen on display, LED solid on
         STOPPED -> IDLE (reset)
    """
    IDLE, RUNNING, STOPPED = range(3)

    def __init__(self):
        super().__init__()
        self.got_interrupted = False
        self.state = Stopwatch.IDLE
        self.led_on = True
        self.start_time = 0.0
        self.elapsed = 0.0
        self.was_pressed = False
        self.digits = "0000"                  # shown as 000.0
        self.dp = [False, False, True, False]  # decimal point after 3rd digit

    def run(self):
        set_led(False)
        self.update_time()
        self.monitor_button()
        while not self.got_interrupted:
            activate_displays(self.digits, decimal_point=self.dp)
        clear_displays()
        set_led(False)

    # Refresh the display digits every 100 ms
    def update_time(self):
        if not self.got_interrupted:
            if self.state == Stopwatch.RUNNING:
                self.elapsed = monotonic() - self.start_time
            tenths = int(self.elapsed * 10) % 10000   # wraps after 999.9 s
            self.digits = f"{tenths:04d}"
            Timer(0.1, self.update_time).start()

    # Poll the button; act on the *release* edge (pressed -> released)
    def monitor_button(self):
        if not self.got_interrupted:
            pressed = get_button_pressed()
            if self.was_pressed and not pressed:
                self.advance_state()
            self.was_pressed = pressed
            Timer(0.02, self.monitor_button).start()

    def advance_state(self):
        if self.state == Stopwatch.IDLE:
            self.start_time = monotonic()
            self.elapsed = 0.0
            self.state = Stopwatch.RUNNING
            self.led_on = True
            self.blink_led()
        elif self.state == Stopwatch.RUNNING:
            self.elapsed = monotonic() - self.start_time
            self.state = Stopwatch.STOPPED
            set_led(True)
        else:
            self.elapsed = 0.0
            self.state = Stopwatch.IDLE
            set_led(False)

    # LED blinks (1 s period) only while RUNNING
    def blink_led(self):
        if not self.got_interrupted and self.state == Stopwatch.RUNNING:
            set_led(self.led_on)
            self.led_on = not self.led_on
            Timer(0.5, self.blink_led).start()

    def stop(self):
        self.got_interrupted = True
        clear_displays()
        set_led(False)


def main():
    clock = None
    channels_set = False
    clock_pattern = compile(r"([12]?)(\d):([0-5])(\d)")
    timer_pattern = compile(r"(\d{1,2}):([0-5]\d)")

    try:
        parser = ArgumentParser(description='Seven-Segment Clock Display')
        parser.add_argument('mode',
                            default='clock',
                            const='clock',
                            nargs='?',
                            choices=['clock', 'timer', 'stopwatch', 'freeform'],
                            help='list of modes (default: %(default)s)')
        parser.add_argument('-a',
                            '--alarm',
                            action='store',
                            help="Alarm time, H:MM format (24hr)")
        parser.add_argument('-m',
                            '--music',
                            action='store',
                            help="Music to play as alarm")
        parser.add_argument('-t',
                            '--timerstart',
                            action='store',
                            help="Timer start, MM:SS format")

        args = parser.parse_args()

        # Setup and Initialize the GPIO pins
        init_display(channels_set)

        if args.mode == 'clock':
            alarm = None
            music_file = None
            if args.alarm is not None:
                m = clock_pattern.match(args.alarm)
                if m is None:
                    print(f"ERROR: Invalid alarm argument '{args.alarm}'. Must be 'H:MM'")
                else:
                    print(f"Alarm set to {args.alarm}")
                    alarm = args.alarm.replace(":", "")
                    if m.group(1) == '':
                        alarm = " " + alarm
                    if args.music is not None:
                        if path.isfile(args.music):
                            music_file = args.music
                        else:
                            print(f"ERROR: Cannot find '{args.music}' file")

            print("Running 'clock' mode ...")
            clock = Clock()
            clock.set_alarm(alarm)
            clock.set_music(music_file)
            clock.start()
            # Stay in 'clock' mode until Ctrl+c
            while True:
                sleep(1.0)

        elif args.mode == 'stopwatch':
            print("Running 'stopwatch' mode ...")
            clock = Stopwatch()
            clock.start()
            # Stay in 'stopwatch' mode until Ctrl+c
            while True:
                sleep(1.0)

        elif args.mode == 'timer':
            if args.timerstart is None:
                raise ValueError("ERROR: 'timer' mode requires --timerstart MM:SS")
            m = timer_pattern.fullmatch(args.timerstart.strip())
            if m is None:
                raise ValueError(
                    f"ERROR: Invalid timer argument '{args.timerstart}'. Must be 'MM:SS' (seconds 00-59)")
            seconds = int(m.group(1)) * 60 + int(m.group(2))
            if seconds == 0:
                raise ValueError("ERROR: Timer must be greater than 00:00")

            print(f"Running 'timer' mode, counting down from {args.timerstart} ...")
            clock = CountdownTimer(seconds)
            clock.start()
            # Stay in 'timer' mode until Ctrl+c
            while True:
                sleep(1.0)

        else:   # args.mode == 'freeform'

            # Let user enter 4 characters
            string = input("Enter what you want the clock display to print: ")

            # Parse Clock entry
            m = clock_pattern.match(string)
            if m is None:
                pass
            elif m.group(1) == '2' and m.group(2) not in "0123":
                raise ValueError("Clock - Invalid entry")
            else:
                print("Valid clock entry")
                # Sets the Digits
                if m.group(1) == '':
                    digits = " "
                else:
                    digits = m.group(1)
                for i in range(2, 5):
                    digits += m.group(i)
                while True:
                    activate_displays(digits, set_colon=True)
            print("not a clock entry")

            # Parse number
            try:
                # noinspection PyUnusedLocal
                value = float(string)
                print("Valid number")
                # TODO: write your code here!
                # Watch for negative values, floating points...
            except ValueError:
                pass
                print("not a number")

            # Parse anything else
            valid_char = ''.join(list(SEGS_FOR_CHAR.keys())).replace("-", "\\-").replace("[","\[").replace("]","\]")
            print(valid_char)
            pattern = compile(
                rf"([{valid_char}])?(\.)?([{valid_char}])?(\.)?(:)?([{valid_char}])?(\.)?(')?([{valid_char}])?(\.)?")
            m = pattern.match(string)
            if m is None:
                pass
            elif m.groups() != (None, None, None, None, None, None, None, None, None, None):
                digit_group_indexes = [1, 3, 6, 9]
                dp_group_indexes = [2, 4, 7, 10]
                print(m.groups())
                digits = ""
                dp = [False] * 4
                for i in digit_group_indexes:
                    if m.group(i) is None:
                        digits += " "
                    else:
                        digits += m.group(i)
                dp_idx = 0
                for i in dp_group_indexes:
                    dp[dp_idx] = m.group(i) is not None
                    dp_idx += 1
                set_colon = m.group(5) is not None
                set_thousand = m.group(8) is not None
                while True:
                    activate_displays(digits, decimal_point=dp, set_colon=set_colon, set_thousand=set_thousand)

            digits = "-Err"
            print(f"Could not parse entry, showing: '{digits}'")
            while True:
                activate_displays(digits)

    except KeyboardInterrupt:
        if clock is not None:
            clock.stop()
        print("\b\b  \nCtrl+c pressed, exiting")
    except ValueError as e:
        print(e)
    except Exception:
        print("-" * 60)
        print_exc(file=stdout)
        print("-" * 60)
    finally:
        cleanup()


if __name__ == "__main__":
    main()
