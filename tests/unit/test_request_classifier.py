import pytest
from vision_core.nlu.request_classifier import RequestClassifier, RequestType

@pytest.fixture
def classifier():
    return RequestClassifier()

def test_task_open_firefox(classifier):
    res = classifier.classify("Open Firefox")
    assert res.request_type == RequestType.TASK
    assert not res.is_problem
    assert res.is_actionable

def test_task_open_firefox_and_gmail(classifier):
    res = classifier.classify("Open Firefox and go to Gmail")
    assert res.request_type == RequestType.TASK
    assert not res.is_problem

def test_task_open_display_settings(classifier):
    res = classifier.classify("Open Windows Display settings")
    assert res.request_type == RequestType.TASK

def test_task_delete_temp_files(classifier):
    res = classifier.classify("Delete temporary files")
    assert res.request_type == RequestType.TASK

def test_task_check_wifi_enabled(classifier):
    res = classifier.classify("Check whether WiFi is enabled")
    assert res.request_type == RequestType.TASK

def test_problem_wifi_not_working(classifier):
    res = classifier.classify("My WiFi isn't working.")
    assert res.request_type == RequestType.PROBLEM
    assert res.is_problem

def test_problem_no_internet_find_out_why(classifier):
    res = classifier.classify("My laptop has no internet, find out why")
    assert res.request_type == RequestType.PROBLEM
    assert res.is_problem

def test_problem_why_is_computer_slow(classifier):
    res = classifier.classify("Why is my computer slow?")
    assert res.request_type == RequestType.PROBLEM
    assert res.is_problem

def test_problem_sound_not_working(classifier):
    res = classifier.classify("My computer has no sound")
    assert res.request_type == RequestType.PROBLEM
    assert res.is_problem

def test_problem_browser_crashed(classifier):
    res = classifier.classify("My browser crashed")
    assert res.request_type == RequestType.PROBLEM
    assert res.is_problem

def test_question_what_is_ip(classifier):
    res = classifier.classify("What is my IP address?")
    assert res.request_type == RequestType.QUESTION
    assert not res.is_problem

def test_question_how_much_ram(classifier):
    res = classifier.classify("How much RAM do I have left?")
    assert res.request_type == RequestType.QUESTION

def test_mixed_fix_wifi_and_email_it(classifier):
    res = classifier.classify("Fix my WiFi and email IT if you cannot")
    assert res.request_type == RequestType.MIXED
    assert res.is_problem
    assert res.is_actionable

def test_ambiguous_empty(classifier):
    res = classifier.classify("")
    assert res.request_type == RequestType.AMBIGUOUS
    assert not res.is_actionable
