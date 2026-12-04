/**
 * StudyFlow AI: creates the two Google Forms used in Capstone Project 2.
 *
 *   1. "StudyFlow AI: user evaluation"     (RO3: task success, SUS, perceived effectiveness)
 *   2. "StudyFlow AI: requirement survey"  (validates the functional requirements FR1-FR6)
 *
 * How to use (about 3 minutes; full steps in HOW_TO_CREATE_THE_FORMS.md):
 *   1. Open https://script.google.com while signed in to the Google account that should own the forms.
 *   2. New project -> delete the sample code -> paste this whole file -> Save.
 *   3. Set APP_URL below to the public address of the app.
 *   4. Choose the function "createAllForms" in the toolbar and click Run. Allow the requested permissions.
 *   5. Open "Execution log": it lists the link to share and the edit link of each form, and the response sheet.
 *
 * Both forms collect NO e-mail addresses, names or student IDs. Each form saves its answers in a new Google Sheet
 * in your Drive. Export that sheet as CSV and run the importer in the app folder:
 *   python -m evaluation.google_forms evaluation   --input "<downloaded CSV>"
 *   python -m evaluation.google_forms requirements --input "<downloaded CSV>"
 * The importer finds questions by their wording: if you edit a question, keep its key words.
 */

var APP_URL = 'https://studyflow-ai-cp2.streamlit.app';   // public test website (change if the address changes)
var PROJECT_LINE = 'Capstone Project 2, Bachelor of Software Engineering, Sunway University';

var AGREE = ['Strongly disagree', 'Strongly agree'];
var YEARS = ['Year 1', 'Year 2', 'Year 3', 'Year 4', 'Postgraduate'];
var PROGRAMMES = ['Computing / IT', 'Engineering', 'Business', 'Science', 'Arts / Social sciences'];
var TOOLS = ['Paper planner or notebook', 'Phone or computer calendar', 'To-do app (e.g. Todoist or TickTick)',
             'Notion or similar', 'I do not use any tool'];

var CONSENT_TEXT =
  'You are invited to take part in a short study for a final-year software engineering project. ' +
  'Participation is voluntary and you may stop at any time without giving a reason. ' +
  'No names, e-mail addresses or student IDs are collected, and results are reported only as group summaries. ' +
  'Please do not write personal or confidential information in any answer.';


function createAllForms() {
  createUserEvaluationForm();
  createRequirementSurveyForm();
}


/* ---------------------------------------------------------------- common helpers */
function newForm_(title, description) {
  var form = FormApp.create(title);
  form.setDescription(description);
  form.setCollectEmail(false);
  form.setAllowResponseEdits(false);
  form.setProgressBar(true);
  form.setShowLinkToRespondAgain(false);
  form.setAcceptingResponses(true);
  try { form.setRequireLogin(false); } catch (e) { /* only exists for Google Workspace accounts */ }
  if (typeof form.setPublished === 'function') { form.setPublished(true); }
  return form;
}

function consent_(form, question) {
  var item = form.addMultipleChoiceItem().setTitle(question).setHelpText(CONSENT_TEXT).setRequired(true);
  item.setChoices([
    item.createChoice('Yes, I agree to take part', FormApp.PageNavigationType.CONTINUE),
    item.createChoice('No, I do not want to take part', FormApp.PageNavigationType.SUBMIT)
  ]);
}

function choice_(form, title, choices, required) {
  return form.addMultipleChoiceItem().setTitle(title).setChoiceValues(choices).setRequired(required !== false);
}

function checkbox_(form, title, choices, other) {
  return form.addCheckboxItem().setTitle(title).setChoiceValues(choices).showOtherOption(!!other).setRequired(true);
}

function scale_(form, title, labels, required) {
  var l = labels || AGREE;
  return form.addScaleItem().setTitle(title).setBounds(1, 5).setLabels(l[0], l[1]).setRequired(required !== false);
}

function open_(form, title, help) {
  var item = form.addParagraphTextItem().setTitle(title).setRequired(false);
  if (help) { item.setHelpText(help); }
  return item;
}

function finish_(form, label) {
  var sheet = SpreadsheetApp.create(form.getTitle() + ' (responses)');
  form.setDestination(FormApp.DestinationType.SPREADSHEET, sheet.getId());
  var url = form.getPublishedUrl();
  var shortUrl = url;
  try { shortUrl = form.shortenFormUrl(url); } catch (e) { /* the long link works too */ }
  Logger.log('%s\n  Share this link:  %s\n  Edit the form:    %s\n  Responses sheet:  %s',
             label, shortUrl, form.getEditUrl(), sheet.getUrl());
}


/* ---------------------------------------------------------------- 1. user evaluation (RO3) */
var TASKS = [
  'Task 1 - Add the assignment "Marketing report", due next Friday 17:00, 3 hours, importance 4.',
  'Task 2 - Change the deadline of "Marketing report" to next Monday 12:00.',
  'Task 3 - Find which task the system recommends first, and why.',
  'Task 4 - Add a fixed class tomorrow 10:00-12:00, then generate a study schedule and save the suggested blocks.',
  'Task 5 - Open the weekly calendar and check what is planned for tomorrow.',
  'Task 6 - Ask the chatbot what is due this week and compare the answer with the task list.',
  'Task 7 - Using only the chatbot, add "Quiz revision due Thursday 8pm" and confirm it.',
  'Task 8 - Find a reminder in the Reminder Centre, then snooze or dismiss it.'
];
var TASK_RESULTS = ['Completed easily', 'Completed, with some difficulty', 'Could not complete', 'Did not try'];

// System Usability Scale (Brooke, 1996). Keep the wording and the order unchanged.
var SUS = [
  'I think that I would like to use this system frequently.',
  'I found the system unnecessarily complex.',
  'I thought the system was easy to use.',
  'I think that I would need the support of a technical person to be able to use this system.',
  'I found the various functions in this system were well integrated.',
  'I thought there was too much inconsistency in this system.',
  'I would imagine that most people would learn to use this system very quickly.',
  'I found the system very cumbersome to use.',
  'I felt very confident using the system.',
  'I needed to learn a lot of things before I could get going with this system.'
];

var EFFECTIVENESS = [
  'The priority recommendations helped me decide what to do first.',
  'The suggested study schedule was realistic.',
  'The reminders would help me avoid missing deadlines.',
  'The chatbot answers were accurate and useful.',
  'I understood why the system made its recommendations.',
  'I would trust the recommendations of the system.',
  'After using StudyFlow AI, I feel confident managing my assignment deadlines.',
  'Overall, StudyFlow AI would be useful for managing my studies.'
];

function createUserEvaluationForm() {
  var form = newForm_('StudyFlow AI: user evaluation',
    'StudyFlow AI is an AI-assisted study planner built for ' + PROJECT_LINE + '. ' +
    'This form takes about 20-25 minutes, including the time to try the app.');
  form.setConfirmationMessage('Thank you for testing StudyFlow AI. Your answers have been recorded.');

  consent_(form, 'Do you agree to take part in this evaluation?');

  form.addPageBreakItem().setTitle('About you');
  choice_(form, 'Year of study', YEARS);
  choice_(form, 'Programme area', PROGRAMMES).showOtherOption(true);
  checkbox_(form, 'Which tools do you currently use to plan your study?', TOOLS, true);
  scale_(form, 'Before using StudyFlow AI: I feel confident managing my assignment deadlines.');

  form.addPageBreakItem().setTitle('Try the app')
    .setHelpText('Open the app in a new tab: ' + APP_URL + '\n\n' +
      'It already contains made-up example tasks and classes. Please use made-up details only. ' +
      'Keep the app open, do the eight tasks below in order, and record how each one went. ' +
      'The same task list is in the app sidebar under "Test tasks (T1-T8)". ' +
      'If something does not work, skip it and choose "Could not complete": that is useful information too.');
  for (var i = 0; i < TASKS.length; i++) { choice_(form, TASKS[i], TASK_RESULTS); }
  form.addTextItem().setTitle('About how many minutes did the eight tasks take you in total?')
    .setValidation(FormApp.createTextValidation().requireNumberBetween(1, 240)
      .setHelpText('Enter a number of minutes, for example 15.').build())
    .setRequired(false);

  form.addPageBreakItem().setTitle('Usability')
    .setHelpText('For each statement, choose how much you agree. Answer quickly with your first reaction.');
  for (var s = 0; s < SUS.length; s++) { scale_(form, SUS[s]); }

  form.addPageBreakItem().setTitle('The AI features');
  for (var e = 0; e < EFFECTIVENESS.length; e++) { scale_(form, EFFECTIVENESS[e]); }

  form.addPageBreakItem().setTitle('Your comments')
    .setHelpText('All questions on this page are optional. Please do not include personal details.');
  open_(form, 'Which feature was the most useful, and why?');
  open_(form, 'What was the most confusing or difficult part?');
  open_(form, 'What one improvement would you suggest?');
  open_(form, 'Did you disagree with any recommendation? Which one, and why?');
  open_(form, 'Write two or three questions you would ask a study-assistant chatbot.',
    'For example: "What should I study tonight?" These help improve the chatbot.');

  finish_(form, 'USER EVALUATION FORM');
}


/* ---------------------------------------------------------------- 2. requirement survey */
var PROBLEMS = [
  'I sometimes miss deadlines or submit work at the last minute.',
  'I find it hard to decide which task to do first when several are due.',
  'Planning when to study takes me a lot of time and effort.',
  'I often underestimate how long a task will take.',
  'I ignore or forget the reminders from the apps I use now.',
  'The planning tools I use now do not adapt to my habits.'
];

var FEATURES = [
  'Adding, editing and tracking tasks with deadlines',
  'Automatic priority ranking of my tasks, with an explanation of why',
  'Reminders that adapt to how I respond to them',
  'Automatic study-schedule suggestions that fit around my classes',
  'A chatbot that answers questions about my tasks and can add tasks',
  'A weekly calendar of classes, study sessions and deadlines',
  'Progress insights, such as on-time completion rate',
  'Keeping my data on my own device (privacy)'
];

function createRequirementSurveyForm() {
  var form = newForm_('StudyFlow AI: requirement survey',
    'A short survey about how students manage study tasks and deadlines, for ' + PROJECT_LINE + '. ' +
    'It takes about 5 minutes. You do not need to use any app.');
  form.setConfirmationMessage('Thank you! Your answers have been recorded.');

  consent_(form, 'Do you agree to take part in this survey?');

  form.addPageBreakItem().setTitle('About you');
  choice_(form, 'Year of study', YEARS);
  choice_(form, 'Programme area', PROGRAMMES).showOtherOption(true);
  choice_(form, 'How many assignments, quizzes or other deadlines do you usually have in a week?',
    ['0-2', '3-4', '5-6', '7 or more']);
  checkbox_(form, 'Which tools do you currently use to plan your study?', TOOLS, true);
  choice_(form, 'How often do you plan your study time in advance?',
    ['Never', 'Rarely', 'Sometimes', 'Often', 'Always']);

  form.addPageBreakItem().setTitle('Problems you face').setHelpText('How much do you agree with each statement?');
  for (var p = 0; p < PROBLEMS.length; p++) { scale_(form, PROBLEMS[p]); }

  form.addPageBreakItem().setTitle('Features of a study planner')
    .setHelpText('How important would each feature be for you?');
  for (var f = 0; f < FEATURES.length; f++) { scale_(form, FEATURES[f], ['Not important', 'Very important']); }

  form.addPageBreakItem().setTitle('Your preferences');
  checkbox_(form, 'When would you like to be reminded before a deadline?',
    ['1 week before', '3 days before', '1 day before', '3 hours before', '1 hour before', '30 minutes before'], false);
  choice_(form, 'What length of study session suits you best?',
    ['30 minutes', '45 minutes', '60 minutes', '90 minutes', '2 hours or more']);
  scale_(form, 'I would trust a task priority recommendation if the app explains its reasons.');
  scale_(form, 'I would be comfortable letting an online AI service read my task titles and deadlines to answer my questions.');
  scale_(form, 'I would use an app like this during the semester.');
  open_(form, 'What is your biggest challenge in managing your study time?');
  open_(form, 'Is there a feature you would want that is not listed above?');

  finish_(form, 'REQUIREMENT SURVEY FORM');
}
