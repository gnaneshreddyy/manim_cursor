import React from "react";
import { useEffect } from "react";
import { useState } from "react";

function Question() {
  const [question, setquestion] = useState("");
  function logwhtentered() {
    console.log("still in froneted", question);
  }

  const handlesend = async () => {
    logwhtentered();
    try {
      const resp = await fetch("http://localhost:3000/chat", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          message: question,
        }),
      });

      const data = await resp.json();
      console.log("Response from the backend:", data);
    } catch (error) {
      console.log(error);
    }
  };
  return (
    <>
      <input
        type="text"
        value={question}
        onChange={(e) => setquestion(e.target.value)}
      />
      <button onClick={handlesend}>Click here</button>
    </>
  );
}

export default Question;
