import time, sys, logging

sys.path.append("..")
import src.display

# define the update interval in seconds (6h)
UPDATE_INTERVAL = 21600

class slideshow:
    __time = 0
    __book_list = None
    __display = None
    __timestamp = 0
    __current_book = 0

    interrupt_update = False
    __last_update = 0

    def __init__(self, period, book_list, display) -> None:
        self.__time = period
        self.__book_list = book_list
        self.__display = display
        self.__last_update = time.time()
        pass

    def run(self) -> None:

        if not self.__book_list:
            logging.error("Book list is empty, nothing to display")
        else:
            book = self.__book_list[self.__current_book]
            try:
                # display the next book
                self.__display.display_wakeUp()
                self.__display.display_image(book.get_cover())
            except Exception as e:
                # don't let a single bad cover / transient hardware glitch
                # kill the slideshow and freeze the display forever
                logging.error(f"Failed to display '{book.get_cover()}': {e}")

            # advance regardless of success, so a broken cover doesn't get retried forever
            self.__current_book = (self.__current_book + 1) % len(self.__book_list)

        # check if the update interval has passed
        if ((time.time() - self.__last_update) > UPDATE_INTERVAL):
            # update the last update timestamp
            self.__last_update = time.time()
            self.interrupt_update = True

        pass

    def update_done(self, book_list, clear_when_empty=False) -> None:
        # E-ink would otherwise keep showing a cover that just aged out.
        if clear_when_empty and self.__book_list and not book_list:
            try:
                self.__display.display_wakeUp()
                self.__display.display_clear()
            except Exception as e:
                logging.error(f"Failed to clear the previous cover: {e}")

        # update the book list
        self.__book_list = book_list
        # reset the update flag
        self.interrupt_update = False
        self.__current_book = 0
        pass
