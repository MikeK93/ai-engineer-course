# Admin-provisioned sign-in with username and password

An **Admin** creates each **User** with a username, a password, and one role (**Investor**, **Broker**, or **Admin**). The person signs in with that username and password. One **API Key** stays bound to that **User** for **Rate Limit** and **Key Budget**; the person never submits the key. There is no self-signup and no email password reset.

## Considered Options

- The **API Key** is the sign-in secret.