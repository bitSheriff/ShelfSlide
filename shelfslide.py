import os
import yaml
import json
import requests
import sys
import random
import subprocess
import logging
import time
import argparse
import glob
from datetime import date, timedelta

## own modules
sys.path.append("..")
import src.book as Book
import src.display as Display
import src.slideshow as Slideshow

SLIDESHOW_MIN_SLEEP = 300 # min 5min sleep

##
# @brief Download a cover image from a URL
# @return True on success, False otherwise
def download_covers(url, path):
    try:
        response = requests.get(url)
        response.raise_for_status()  # Check for any HTTP errors
        with open(path, 'wb') as file:
            file.write(response.content)
        return True
    except requests.exceptions.RequestException as e:
        logging.error(f"Failed to download image from {url}: {e}")
        return False

##
# @brief Check the whole download without saving a cover or using the cache
def cover_link_error(url):
    if not isinstance(url, str) or not url.strip():
        return "missing cover URL"

    try:
        with requests.get(url, stream=True, timeout=10) as response:
            if not 200 <= response.status_code < 300:
                return f"HTTP {response.status_code}"
            size = sum(len(chunk) for chunk in response.iter_content(chunk_size=65536))
            if size == 0:
                return "empty download"
    except requests.exceptions.Timeout:
        return "download timed out"
    except requests.exceptions.ChunkedEncodingError:
        return "incomplete download"
    except (requests.exceptions.InvalidURL, requests.exceptions.MissingSchema, requests.exceptions.InvalidSchema):
        return "invalid cover URL"
    except requests.exceptions.RequestException as error:
        return f"download failed ({type(error).__name__})"
    return None


##
# @brief Check all cover links in the configured books.json
def check_cover_links(config):
    books = config.get("books") if isinstance(config, dict) else None
    book_dir = books.get("dir") if isinstance(books, dict) else None
    if not isinstance(book_dir, str) or not book_dir.strip():
        print("Set books.dir in config.yaml to the directory containing books.json", file=sys.stderr)
        return 1

    path = os.path.join(book_dir, "books.json")
    try:
        with open(path, encoding="utf-8") as file:
            library = json.load(file)
        if not isinstance(library, dict) or not isinstance(library.get("read"), list):
            raise ValueError("expected a list under 'read'")
    except (OSError, ValueError) as error:
        print(f"Cannot read {path}: {error}", file=sys.stderr)
        return 1

    passed = failed = local = 0
    for index, entry in enumerate(library["read"], start=1):
        if not isinstance(entry, dict):
            entry = {}
        cover = entry.get("cover")
        if not isinstance(cover, dict) or cover.get("urlType") not in ("local", "link"):
            error = "expected cover.urlType to be 'link' or 'local'"
        elif cover["urlType"] == "local":
            local += 1
            continue
        else:
            error = cover_link_error(cover.get("url"))

        if error:
            failed += 1
            print(f"Book {index} ({entry.get('title') or 'untitled'}): {error}", file=sys.stderr)
        else:
            passed += 1

    print(f"Cover links: {passed} passed, {failed} failed, {local} local skipped")
    return 1 if failed else 0

##
# @brief Generate a cover filename from the author and title
def generate_coverfilename(author, title):
    author = author.replace(" ", "-").lower()
    title = title.replace(" ", "-").lower()
    return f"{author}_{title}.jpg"

##
# @brief Sort the book list according to the preferred mode
def sort_books(books, mode):
    if mode == "desc":
        books.sort(key=lambda x: x.date, reverse=True)
    elif mode == "asc":
        books.sort(key=lambda x: x.date, reverse=False)
    elif mode == "rand":
        random.shuffle(books)
    else:
        # do nothing
        return books
    newBk = books
    return newBk

##
# @brief Select books by read date before resolving or downloading covers.
def filter_read_dates(entries, read_filter, today):
    if read_filter == "all":
        return entries
    if read_filter == "this_year":
        first_day = today.replace(month=1, day=1)
    elif read_filter == "last_365_days":
        first_day = today - timedelta(days=364)  # today counts as one day
    else:
        raise ValueError(f"Unknown books.readFilter: {read_filter!r}")

    selected = []
    for entry in entries:
        try:
            read_date = date.fromisoformat(entry.get('date'))
        except (TypeError, ValueError):
            logging.warning(f"Skipping '{entry['title']}' - missing or invalid read date")
            continue
        if first_day <= read_date <= today:
            # Existing slideshow modes sort dates as strings.
            selected.append({**entry, "date": read_date.isoformat()})
    return selected

##
# Check if the cover was already downloaded once
def cover_exists(name, dir):
    files = glob.glob(dir+name)
    if len(files) == 0:
        return False
    else:
        return True

##
# @brief Load the book library from a json file
# @note Books whose cover cannot be resolved (missing local file, failed
#       download) are skipped instead of being added with a broken path,
#       which would otherwise crash the slideshow later on.
def load_bookLibrary(file, cover_dir, offlineOnly):
    list = []
    for entry in file['read']:
        cover = entry['cover']
        bk = Book.Book(entry['title'], entry['author'], cover_dir+"/"+cover['url'], entry['date'])

        if (cover['urlType'] == "link") and (not offlineOnly):
            cover_path = cover_dir + "/cache/" + generate_coverfilename(entry['author'], entry['title'])
            if cover_exists(generate_coverfilename(entry['author'], entry['title']), cover_dir + "/cache/"):
                bk.set_cover(cover_path)
            elif download_covers(cover['url'], cover_path):
                bk.set_cover(cover_path)
            else:
                logging.warning(f"Skipping '{entry['title']}' - cover download failed")
                continue
        elif cover['urlType'] == "local" and not os.path.isfile(bk.get_cover()):
            logging.warning(f"Skipping '{entry['title']}' - local cover not found: {bk.get_cover()}")
            continue

        list.append(bk)
    return list

##
# @brief Configure the argument parser
def config_args():
    parser = argparse.ArgumentParser(prog='ShelfSlide',
                                     description='Show your read books on an e-paper display',
                                     epilog='For more information please visit github.com/bitSheriff/ShelfSlide')

    network = parser.add_mutually_exclusive_group()
    network.add_argument('--offline', '-o', action='store_true', help='Option to run ShelfSlide offline, without downloading covers')
    network.add_argument('--dryrun',  '-d', action='store_true', help='Check cover downloads in books.json and exit without starting the display')
    parser.add_argument('--clear',   '-c', action='store_true', help='Just clear the display and exit')
    parser.add_argument('--time',    '-t', default=0, type=int,  help='Time between slides in seconds')
    parser.add_argument('--update',  '-u', action='store_true', help='Update the application from the git repository')
    parser.add_argument('--verbose', '-v', action='store_true', help='Log all happenings')
    parser.add_argument('--show',    '-s', default="",          help='Show given picture')
    parser.add_argument('--logo',    '-l', action='store_true', help='Just show the logo and exit')


    # return the parsed arguments
    return parser.parse_args()

##
# Clean the downloaded covers
def clean_cache(cover_dir):
    path = cover_dir + "/cache/"
    
    for file in os.listdir(path):
        file_path = os.path.join(path, file)
        if os.path.isfile(file_path):
            os.remove(file_path)

def file_is_media(path):
    media_extensions = (".jpeg", ".jpg", ".png")

    if not os.path.isfile(path):
        return False

    return path.lower().endswith(media_extensions)


def load_simple_bookLibrary(cover_dir):
    book_list = []

    for file in os.listdir(cover_dir):
        file_path = os.path.join(cover_dir, file)
        if file_is_media(file_path):
            bk = Book.Book(title = "", author = "", cover = file_path, date = "")
            book_list.append(bk)

    random.shuffle(book_list)
    return book_list

##
# @brief Update the book library from a git repository
def update_bookLibrary(book_dir, cover_dir, is_git, slide_mode, offlineOnly, clean, simpleMode, read_filter="all"):
    if is_git:
        original_directory = os.getcwd()
        os.chdir(book_dir)
        subprocess.run(["git", "pull"])
        os.chdir(original_directory) # change back to original directory

    if simpleMode:
        return load_simple_bookLibrary(cover_dir)

    with open(book_dir+"/books.json",'r') as file:
        books_file = json.load(file)

    books_file['read'] = filter_read_dates(books_file['read'], read_filter, date.today())

    # check if the old covers should be removed before downloading the new
    if clean:
        clean_cache(cover_dir)

    book_list = load_bookLibrary(books_file, cover_dir, offlineOnly)
    book_list = sort_books(book_list, slide_mode)
    return book_list

def load_configured_books(config, offlineOnly):
    books = config['books']
    return update_bookLibrary(
        books['dir'], os.path.join(books['dir'], "media"), books['git'],
        config['slideshow']['mode'], offlineOnly, books['clean'], books['simpleMode'],
        read_filter=books.get('readFilter', 'all'),
    )

def error_exit(display, text):
        logging.error(text)
        display.display_logo()
        sys.exit(0)

def logging_config(verbose):

    # set the logging to the console
    if verbose:
        logging.basicConfig(level=logging.DEBUG)
    else:
        logging.basicConfig(level=logging.CRITICAL)

    # set the logging to a file
    logging.basicConfig(filename='shelfslide.log', filemode='w', format='%(name)s - %(levelname)s - %(message)s')


##
# @brief Main function
def main():

    # configure the arg parser
    parser = config_args()

    # load the config file
    try:
        with open('config.yaml', 'r') as file:
            config_file = yaml.safe_load(file)
    except (OSError, ValueError, yaml.YAMLError) as error:
        sys.exit(f"Cannot read config.yaml: {error}")

    if parser.dryrun:
        sys.exit(check_cover_links(config_file))

    # configure the logging
    logging_config(parser.verbose)

    # configure the display
    display = Display.create_display(config_file['display']['type'],
                                config_file['display']['width'],
                                config_file['display']['height'],
                                config_file['display']['colors'],
                                config_file['display']['rot_inv'],
                                config_file['display'].get('driver', 'auto'))
    


    # check if the update flag is set 
    if parser.update:
        subprocess.run(["git", "pull"])
        print("Updated ShelfSlide\n Please restart the application")
        error_exit(display, "")

    # check if the clear flag is set
    if parser.clear:
        # clear the display and exit
        display.display_clear()
        sys.exit(0)

    # check if the logo flag is set
    if parser.logo:
        # show the logo and exit
        display.display_logo()
        sys.exit(0)
    
    # check if the show flag is set
    if parser.show != "":
        # show the given picture
        display.display_image(parser.show)
        sys.exit(0)

    # get the books
    book_list = load_configured_books(config_file, parser.offline)
    books = config_file['books']
    filtering = not books['simpleMode'] and books.get('readFilter', 'all') != 'all'

    slideshow_sleep = max( config_file['slideshow']['interval'], SLIDESHOW_MIN_SLEEP)

    # override the configured tme if the user specified one (allowed to be less than 5min)
    if parser.time != 0:
        slideshow_sleep = parser.time

    # init the slideshow
    slideshow = Slideshow.slideshow(int(slideshow_sleep), book_list, display)

    # main part of the application
    while True:
        # run the slideshow
        slideshow.run()

        # halt the application, save battery
        time.sleep(slideshow_sleep)

        # check if an update is needed
        if slideshow.interrupt_update:
            book_list = load_configured_books(config_file, parser.offline)
            slideshow.update_done(book_list, clear_when_empty=filtering)

##
# @brief Main function
if __name__ == "__main__":
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    main()
