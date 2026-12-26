/* The tests of the email and the notifications on the General page. */

function runEmailTest() {
  return runCard("email", TESTS.emailUrl,
                 { recipient: document.getElementById("email-recipient").value.trim() });
}

function runNotifyTest() {
  return runCard("notify", TESTS.notifyUrl, {});
}
