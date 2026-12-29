# What maintainers ask for in review

Quotes from maintainer reviews on this repository, January 2025 to December 2026, grouped by what they asked for. Use them to check a diff before you hand it over.

When you review, write one or two lines about the code. Point at the simpler option instead of describing the problem at length.

## Too much code

- "Rewrite this whole MR only using existing models and existing code. No changes more than 150 lines allowed." ([3630](https://github.com/ohcnetwork/care/pull/3630)). The limit was for that PR. The point is to reuse what exists.
- "Remove all the comments and keep just the changes requested." ([3430](https://github.com/ohcnetwork/care/pull/3430))
- "Please remove unnecessary comments" ([3924](https://github.com/ohcnetwork/care/pull/3924))
- "This can be made much much more simple, closing this implementation" ([3536](https://github.com/ohcnetwork/care/pull/3536))
- "We already have a method to send SMS why repeat code ?" ([3630](https://github.com/ohcnetwork/care/pull/3630))
- "This could just be `[organization.id, *organization.managing_organizations]` right ?", on a loop that built the same list ([3586](https://github.com/ohcnetwork/care/pull/3586))
- "No need to explicitly state the field name if its the same as the filter name" ([3694](https://github.com/ohcnetwork/care/pull/3694))
- "Pydantic already performs the required validations" ([3562](https://github.com/ohcnetwork/care/pull/3562))
- "Why?", on a line the change did not need ([3546](https://github.com/ohcnetwork/care/pull/3546), [3445](https://github.com/ohcnetwork/care/pull/3445))
- "There is only one save operation, why the atomic request ?" ([2711](https://github.com/ohcnetwork/care/pull/2711))
- "If the retrieve API already gives all the attachments why the separate API ?" ([2856](https://github.com/ohcnetwork/care/pull/2856))
- "If retrieve is same as list, inherit instead of re-writing it." ([2856](https://github.com/ohcnetwork/care/pull/2856))
- "We already have the object, why are we fetching it again ?" ([3209](https://github.com/ohcnetwork/care/pull/3209))

## Wrong place

- "Add it to the base class before create. No need to override for each." ([3356](https://github.com/ohcnetwork/care/pull/3356))
- "Pass the user into the context and write the validation in pydantic itself." ([3667](https://github.com/ohcnetwork/care/pull/3667))
- "This function should raise a regular exception, this must be handled in the caller, does not make sense for a non API to raise API exceptions." ([3630](https://github.com/ohcnetwork/care/pull/3630))
- "The class should have logic on how the text is rendered, decouple this logic from the send otp function" ([3630](https://github.com/ohcnetwork/care/pull/3630))
- "Lets maybe move this to a base class designed only for OTP views" ([3720](https://github.com/ohcnetwork/care/pull/3720))
- "Change the valueset to include the codes you want, this is not how we solve this problem." ([3422](https://github.com/ohcnetwork/care/pull/3422))
- "This needs to be a configuration on the charge item itself" ([3344](https://github.com/ohcnetwork/care/pull/3344))
- "This project is supposed to be built as a plug, not directly inside Care." ([3601](https://github.com/ohcnetwork/care/pull/3601))
- "Set the value on perform_create and remove it from the spec for create and update" ([2642](https://github.com/ohcnetwork/care/pull/2642))
- "This function should return either true or false and let the implementer write the exception." ([2830](https://github.com/ohcnetwork/care/pull/2830))
- "I dont think the backend should send any message, the message should be assumed based on the response, let the FE maintain the message." ([2830](https://github.com/ohcnetwork/care/pull/2830))
- "Dont use any product name inside care core", on an enum value: "Use some abstract name like drawing" ([2880](https://github.com/ohcnetwork/care/pull/2880))

## Data safety and access

- "I am a bit terrified about this because None is the default value and if the admin changes some other attribute the patient will be marked undead automatically" ([3542](https://github.com/ohcnetwork/care/pull/3542))
- "Update should not get Patient id from url." ([3938](https://github.com/ohcnetwork/care/pull/3938))
- "request need not be present. so instance.request needs to be checked first." ([3938](https://github.com/ohcnetwork/care/pull/3938))
- "The authorization should always be run against model_instance.location" ([3686](https://github.com/ohcnetwork/care/pull/3686))
- "This has `discharge_summary_advice` lets not expose that, lets only expose id, create an OTP Base for this." ([3720](https://github.com/ohcnetwork/care/pull/3720))
- "In a patient scoped API why do you need the patient id in the get parameter as well ?" ([3537](https://github.com/ohcnetwork/care/pull/3537))
- "No AuthZ present" ([3536](https://github.com/ohcnetwork/care/pull/3536))
- "These are encounter tags, not patient tags, lets keep that distinction clear." ([3637](https://github.com/ohcnetwork/care/pull/3637))
- "Lets not return errors unsanitised to the user. There is a possibility it might contain sensitive data. lets only send custom errors" ([3059](https://github.com/ohcnetwork/care/pull/3059))
- "Can you remove the default value, otherwise we wont be able to unset once set." ([3276](https://github.com/ohcnetwork/care/pull/3276))
- "Lets not allow the requester to be updated, let them delete and recreate" ([2773](https://github.com/ohcnetwork/care/pull/2773))

## Queries, locks and cleanup

- "exists and count are two queries doing essentially the same thing." ([3630](https://github.com/ohcnetwork/care/pull/3630))
- "Why are we getting the id's? Cant we just check if it exists ?" ([3873](https://github.com/ohcnetwork/care/pull/3873))
- "adding it as select related would do the join for a rare edge case, its better to be lazy here." ([3673](https://github.com/ohcnetwork/care/pull/3673))
- "Use the cached function instead." and "Use the audit serialize function instead." ([3437](https://github.com/ohcnetwork/care/pull/3437))
- "Introduce Pagination" ([3617](https://github.com/ohcnetwork/care/pull/3617))
- "Release the lock only after the transaction is comitted. move to on_commit hook" ([3783](https://github.com/ohcnetwork/care/pull/3783))
- "Lets use locks in redis instead of select_for_update" ([3632](https://github.com/ohcnetwork/care/pull/3632)). Billing and order locks have since moved to database locks inside the classes in `care/emr/locks/`, so use those classes.
- "Lets hard delete, no point in keeping these", on expired OTP rows ([3632](https://github.com/ohcnetwork/care/pull/3632))
- "Locks are useless unless the booking logic also uses the same lock" ([2711](https://github.com/ohcnetwork/care/pull/2711))
- "Lets not do searches in JSON fields" ([3162](https://github.com/ohcnetwork/care/pull/3162))
- "this API will also become extremely expensive , lets not do permissions for any list API", on adding a `permissions` field to every row of a list response ([2838](https://github.com/ohcnetwork/care/pull/2838)). The list itself still needs its access check.

## Easy to miss

Not quotes. Each of these has been a bug in this repository, or is one that the base classes don't prevent. [`data-integrity.md`](data-integrity.md) has the details.

- A write followed by a `ValidationError` or a 404, outside `transaction.atomic()`. The write stays.
- A loop that saves, with a lookup later in the loop that can fail.
- A check in `get_queryset` that `upsert` never reaches.
- An extra action that returns a collection without the check that the list has.
- A row read before the lock and written after it.
- A Redis lock released before the commit, or not released after an error.
- `update_fields` without the field that `save()` derives.
- A removed line that looked redundant. Ask which commit added it.

## Existing deployments

- "This might require config changes in deployments using SMS" ([3630](https://github.com/ohcnetwork/care/pull/3630))
- "This is correct but changing this will impact application logic of existing users" ([3712](https://github.com/ohcnetwork/care/pull/3712))
- "Can you make this as a plug, that was its fully safe for existing deployments ?" ([3704](https://github.com/ohcnetwork/care/pull/3704))
- "Lets lock this to some known version.", on a `*` dependency ([3450](https://github.com/ohcnetwork/care/pull/3450))

## Naming and enums

- "BaseOTPType", on a base class named `OTPType` ([3630](https://github.com/ohcnetwork/care/pull/3630))
- "We use uppercase throughout the codebase for enums" ([3720](https://github.com/ohcnetwork/care/pull/3720)). Most existing FHIR status enums are lowercase, so match the file.
- `status: CreateDispenseOrderStatusOptions = CreateDispenseOrderStatusOptions.draft`, in place of `| None` ([3427](https://github.com/ohcnetwork/care/pull/3427))
- "All values must be exactly the same as the name" ([2931](https://github.com/ohcnetwork/care/pull/2931))
- "Lets use an Enum here, random strings are not a good idea." ([3059](https://github.com/ohcnetwork/care/pull/3059))
- "Lets use singular form, we are slowly switching to that.", on a route ([3005](https://github.com/ohcnetwork/care/pull/3005))
- "When you abstract something, the whole point is to abstract its features", on a general date check named `onset_check` ([3120](https://github.com/ohcnetwork/care/pull/3120))

## Process

- "Missing tests. Also resolve the comments by the AI bot." ([3727](https://github.com/ohcnetwork/care/pull/3727))
- "I also cant find any tests on this feature, all lines need to be tested with the OTP sending mechanism mocked." ([3630](https://github.com/ohcnetwork/care/pull/3630))
- "Try to get the data of a different patient after logging in. Call the retrieve endpoint and the list endpoint." ([3720](https://github.com/ohcnetwork/care/pull/3720))
- "Need JIRA ticket before merging" ([3750](https://github.com/ohcnetwork/care/pull/3750))
- "Why was my comment removed?" ([3161](https://github.com/ohcnetwork/care/pull/3161))
- "Why was :100 removed? that was a fail safe check" ([3313](https://github.com/ohcnetwork/care/pull/3313))
- "please resolve them with valid reasoning", on open bot comments ([3677](https://github.com/ohcnetwork/care/pull/3677))
