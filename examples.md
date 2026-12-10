# Example questions

Questions visitors ask, with the answers we'd expect.

## 1. Where in Lime Connect can I set a chat to close automatically if there is no response within 10 minutes?

Use the 'Live conversation timeout' in the Widget Editor (Dashboard > Channels > Website > the widget's name) under Chat > Advanced. It sets the time without messages or other activity after which a conversation is considered inactive and ended. Each new chat action restarts the timer, and when it runs out the transcript is sent, add-ons are triggered and the operator's chat slot is freed. Conversations with a chatbot have their own bot conversation timeout, set in the chatbot's (or AI agent's) settings together with an action at timeout.

## 2. Ich möchte die Texte ändern, die unsere Kunden im Chat angezeigt bekommen, wenn wir nicht da sind. Wo kann ich das machen?

Das machen Sie im Widget-Editor, den Sie im Dashboard über Kanäle > Website und einen Klick auf den Namen des Widgets erreichen. Im Bereich Wording (Text) wählen Sie im Dropdown 'Offline-Modus'. Dort stehen die Texte, die angezeigt werden, wenn keiner Ihrer Operatoren verfügbar ist, und eine Vorschau zeigt die Änderungen direkt an.

## 3. How can I test my website widget without putting it on my homepage?

Every website widget can be tested on Lime Connect's own server at https://app.lime-connect.com/um/test/XXXXXX, with XXXXXX replaced by the widget's ID. To find the widget ID, open the widget editor (gear icon > Channels > Website > click the widget's name). The ID is in the URL, e.g. https://app.lime-connect.com/#/settings/channel/web/website/edit/XXXXXX/general.

## 4. What does the "NEW" status mean in the conversations in Lime Connect's Message Center?

NEW marks a new conversation that a contact started while all operators were unavailable. It has no operator messages yet and can be assigned or unassigned. The system sets it, operators cannot set it manually, it triggers the unread counter, and it stays until there is interaction (reassigning keeps it). Status changes through contact or operator activity, or after the conversation timeout set in the Widget Editor under Chat > Advanced. If an operator replied in the offline conversation, it changes from NEW to PENDING once that timeout is reached.

## 5. Gibt es Video-Tutorials zu Lime Connect?

Ja. Unter docs.lime-connect.com/de/video-tutorials gibt es Video-Tutorials zu den Themen Mobile App, AI Automation Hub, WhatsApp Campaigns und Screenflows. Unter „Schnelles Wissen“ (docs.lime-connect.com/de/schnelles-wissen-videos) gibt es außerdem kurze Videos zu einzelnen Features, z. B. zu den Chat-Routing-Varianten, Workflows, AI Agents/Copilot, Analytics-Dashboards und WhatsApp Flows.

## 6. Wie groß dürfen Video- und PDF-Anhänge in einem WhatsApp-Newsletter (WhatsApp-Vorlage) maximal sein? Und gilt für Bilder wirklich ein Limit von 5 MB?

In einer WhatsApp-Vorlage dürfen Videos (MP4 mit H.264/AAC oder 3GP) maximal 16 MB groß sein und Dokumente wie PDFs maximal 100 MB. Ja, für Bilder liegt die maximale Dateigröße bei 5 MB.

## 7. How big can files be that my customers send me in the chat? Is there a limit on how long voice messages can be?

Files up to 100 MB in all common formats. Voice messages have no length limit, only the 100 MB upload limit. Both file and voice message sending can be switched off in the Widget Editor under Chat > Behavior.

## 8. what are the password rules for my team?

At least 14 characters, including at least 2 capital letters and at least 2 non-letters (numbers or special characters). Login verification via a validation link is also available.

## 9. Can I cc a colleague when I answer a customer in the email channel?

No, CC/BCC on replies isn't possible in the email channel (nor forwarding via email). Workaround: use 'Send transcript to a team member' in the 3-dot menu of the Message Center.

## 10. I sent a WhatsApp message to the wrong customer, can I delete it?

No. Operators can only delete sent messages in WebChat, Telegram and Custom Channels, not WhatsApp. Where deletion works, the contact sees 'Deleted message' while the operator can still read it.
