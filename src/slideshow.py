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
        self.__clear_pending = False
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
        # Retry a failed clear on the next library refresh, not every frame.
        if book_list or not clear_when_empty:
            self.__clear_pending = False
        elif self.__book_list or self.__clear_pending:
            try:
                self.__display.display_clear()
                self.__clear_pending = False
            except Exception as e:
                self.__clear_pending = True
                logging.error(f"Failed to clear the previous cover: {e}")

        # update the book list
        self.__book_list = book_list
        # reset the update flag
        self.interrupt_update = False
        self.__current_book = 0
        pass
